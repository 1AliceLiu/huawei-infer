"""Archive one explicitly identified camera frame, byte for byte."""

import argparse
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from uuid import uuid4

from PIL import Image


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "3149"
MAX_BYTES = 32 * 1024 * 1024


def checked_camera_id(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value)
            or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", value, re.I)):
        raise ValueError("无效的相机编号")
    return value


def camera_directory(camera_id, destination):
    # An explicit 3149 destination historically denoted the camera directory itself.
    if Path(destination) == DATA:
        directory = DATA.parent / camera_id
    elif camera_id == "3149":
        directory = Path(destination)
    else:
        directory = Path(destination) / camera_id
    if directory.resolve() != directory.absolute():
        raise ValueError("相机数据目录不能通过链接重定向")
    directory.parent.mkdir(parents=True, exist_ok=True)
    if any(entry.name.lower() == directory.name.lower() and entry.name != directory.name
           for entry in directory.parent.iterdir()):
        raise ValueError("相机目录编号的大小写不一致")
    directory.mkdir(exist_ok=True)
    return directory


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def checked_time(value):
    if not isinstance(value, str) or datetime.fromisoformat(value).utcoffset() is None:
        raise ValueError("时间必须为带时区的 ISO 8601 字符串")
    return value


def read_image(stream):
    data = stream.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("图像为空或超过 32 MiB")
    with Image.open(BytesIO(data)) as img:
        if img.format not in ("JPEG", "PNG") or getattr(img, "n_frames", 1) != 1:
            raise ValueError("需要单帧 JPEG 或 PNG 原图")
        width, height = img.size
        if min(width, height) < 2 or width * height > 32_000_000:
            raise ValueError("图像尺寸超出允许范围")
        if img.getexif().get(274, 1) != 1:
            raise ValueError("请提供方向已与推理画面一致的图像，勿依赖 EXIF 旋转")
        img.load()
        mime = Image.MIME[img.format]
    return data, [width, height], mime, hashlib.sha256(data).hexdigest()


class DirectEndpoint(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def capture(*, file=None, url=None, geometry, captured_at=None, destination=DATA, camera_id="3149"):
    checked_camera_id(camera_id)
    if bool(file) == bool(url):
        raise ValueError("请选择一个原图文件或 HTTP 原图端点")
    if not isinstance(geometry, str) or not geometry.strip():
        raise ValueError("请填写经核实的取点画面几何")
    if captured_at is not None:
        checked_time(captured_at)
    if file:
        with Path(file).open("rb") as stream:
            image = read_image(stream)
        kind, reference = "local_image", "local file"
    else:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("原图端点必须为 HTTP 或 HTTPS")
        try:
            with build_opener(DirectEndpoint).open(url, timeout=10) as stream:
                image = read_image(stream)
        except (URLError, TimeoutError, HTTPException):
            raise ValueError("原图端点未直接返回图像，请核对现场连接和端点") from None
        kind, reference = "http_original_frame", f"{parts.scheme}://{parts.hostname}"
    data, size, mime, digest = image
    now = timestamp()
    metadata = dict(camera_id=camera_id, frame_size=size, image_sha256=digest, content_type=mime,
                    captured_at=captured_at, fetched_at=now, source_kind=kind, source_ref=reference,
                    source_geometry=geometry.strip(), source_crs="EPSG:2326", target_crs="EPSG:4326")
    destination = camera_directory(camera_id, destination)
    target = destination / ("capture-" + uuid4().hex)
    name = "frame.jpg" if mime == "image/jpeg" else "frame.png"
    with TemporaryDirectory(dir=destination) as tmp:
        staged = Path(tmp) / "capture"
        staged.mkdir()
        (staged / name).write_bytes(data)
        (staged / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        staged.rename(target)
    return target / name, target / "metadata.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path)
    source.add_argument("--url")
    parser.add_argument("--camera-id", default="3149")
    parser.add_argument("--geometry", required=True, help="已核对的图像裁切、旋转、缩放和去畸变情况")
    parser.add_argument("--captured-at", help="已知的实际采集时间，须含时区；未知则留空")
    args = parser.parse_args()
    try:
        frame, meta = capture(**vars(args))
    except (ValueError, OSError, Image.DecompressionBombError) as error:
        parser.exit(1, f"采集失败：{error}\n")
    print(frame, meta, sep="\n")


if __name__ == "__main__":
    main()
