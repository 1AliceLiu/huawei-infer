"""Read a named camera's current inference frame from its existing worker."""

import argparse
import json
import re
from urllib.request import ProxyHandler, build_opener
from urllib.parse import urlsplit

if __package__:
    from .capture import capture, checked_camera_id
else:
    from capture import capture, checked_camera_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Worker HTTP URL or private SSH forward")
    parser.add_argument("--camera-id", default="3149", help="Exact camera name or complete camera number")
    args = parser.parse_args()
    camera_id = checked_camera_id(args.camera_id)
    number = re.fullmatch(r"(?:cam|t)?([0-9]+)", camera_id, re.I)
    names = {camera_id}
    if number:
        digits = number[1]
        names.update((digits, f"T{digits}", f"cam{digits}"))
    base = args.base_url.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.query or parsed.fragment:
        raise ValueError("Expected an HTTP(S) worker base URL without query or fragment")
    opener = build_opener(ProxyHandler({}))

    def camera():
        with opener.open(base + "/api/traffic/cameras", timeout=10) as response:
            rows = json.load(response)["cameras"]
        matches = [(index, row) for index, row in enumerate(rows)
                   if row.get("camera_name") in names]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one camera matching {camera_id}")
        index, row = matches[0]
        age = row.get("last_frame_age_s")
        identity = row.get("camera_id")
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError(f"Camera {camera_id} must have a stable identity")
        if row.get("status") != "active" or type(age) not in (int, float) or not 0 <= age <= 3:
            raise ValueError(f"Camera {camera_id} has no verified fresh frame; try after the stream recovers")
        return index, row

    index, before = camera()
    # This worker copies clean frames only while an HTTP preview subscriber is present.
    with opener.open(base + f"/stream/{index}", timeout=15) as preview:
        for _ in range(2):
            if not preview.read(65536):
                raise ValueError("Preview ended before a frame could be obtained")
        current_index, after = camera()
        if current_index != index or after["camera_id"] != before["camera_id"]:
            raise ValueError("Camera identity changed during acquisition")
        frame, metadata = capture(
            camera_id=camera_id,
            url=base + f"/calibration-frame/{index}",
            geometry=f"Production {after['camera_name']} result.orig_img before overlays; original inference frame "
                     "geometry, no additional crop, resize, rotation or undistortion by capture tool",
        )
    print(json.dumps({"frame": str(frame), "metadata": str(metadata),
                      "camera_name": after["camera_name"], "worker_index": index,
                      "last_frame_age_s": after["last_frame_age_s"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
