import http.client
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from PIL import Image

from calibration_stage1.capture import capture
from calibration_stage1.server import Session, make_server


class EditorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        source = self.data / "original.png"
        Image.new("RGB", (100, 80)).save(source)
        self.frame, self.meta = capture(file=source, geometry="test geometry", destination=self.data)
        self.session = Session(self.frame, self.meta, self.data)
        self.server = make_server(self.session, 0)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.annotations = {"lanes": [{"id": "lane-1", "name": "左车道", "polygon": [[1, 1], [80, 2], [30, 79]]}],
                            "points": [{"id": "P1", "x": 4.5, "y": 0}]}

    def request(self, path, payload=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            if payload is None:
                conn.request("GET", path, headers=headers)
            else:
                conn.request("POST", path, json.dumps(payload).encode(),
                             {"Origin": self.origin, "Content-Type": "application/json", **headers})
            response = conn.getresponse()
            body = response.read()
            return response.status, json.loads(body) if "json" in response.getheader("Content-Type") else body
        finally:
            conn.close()

    def post(self, **changes):
        payload = dict(image_sha256=self.session.meta["image_sha256"], revision=0, annotations=self.annotations)
        return self.request("/api/annotations", payload | changes)

    def test_real_http_round_trip_revision_conflicts_and_restart(self):
        self.assertEqual(self.request("/frame.jpg"), (200, self.frame.read_bytes()))
        self.assertEqual(self.request("/api/session")[1]["revision"], 0)
        status, saved = self.post()
        self.assertEqual((status, saved["revision"]), (200, 1))
        self.assertEqual(self.post()[0], 409)
        self.assertEqual(self.post(revision=1, image_sha256="0"*64)[0], 409)
        restored = Session(self.frame, self.meta, self.data).current()
        self.assertEqual(restored["annotations"], self.annotations)
        self.assertEqual(self.request("/api/session")[1], restored)
        self.assertEqual(self.post(revision=1, annotations={"lanes": [], "points": []})[0], 200)
        histories = sorted(self.session.directory.glob("revision-*.json"))
        self.assertEqual(len(histories), 2)
        self.assertEqual(json.loads(histories[0].read_bytes())["annotations"], self.annotations)

    def test_invalid_polygons_points_and_duplicate_identifiers(self):
        lane = self.annotations["lanes"][0]
        point = self.annotations["points"][0]
        bad_polygons = [[[0, 0], [2, 2]], [[1, 1], [1, 1], [5, 0]],
                        [[0, 0], [2, 0], [4, 0]], [[0, 0], [8, 9], [0, 8], [7, 0]],
                        [[0, 0], [100, 0], [1, 60]], [[0, 0], [3, 1], [1, 80]]]
        invalid = [{"lanes": [lane | {"polygon": poly}], "points": []} for poly in bad_polygons]
        invalid += [{"lanes": [lane, lane | {field: "other"}], "points": []} for field in ("id", "name")]
        invalid += [{"lanes": [], "points": [point, point]}, {"lanes": [], "points": [point | {"x": True}]},
                    {"lanes": [], "points": [point | {"x": float("nan")}]},
                    {"lanes": [], "points": [point | {"y": float("inf")}]}]
        for ann in invalid:
            with self.subTest(ann=ann):
                self.assertEqual(self.post(annotations=ann)[0], 400)
        self.assertEqual(self.request("/api/session")[1]["revision"], 0)

    def test_path_allowlist_and_origin(self):
        for path in ["/../metadata.json", "/%2e%2e/server.py", "/capture.py", "/data/3149/"]:
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/api/session", Host="other.invalid")[0], 403)
        self.assertEqual(self.request("/api/annotations", {}, Origin="http://other.invalid")[0], 403)
        self.assertEqual(self.request("/api/annotations", {}, Origin="")[0], 403)
        self.assertEqual(self.request("/api/annotations", {}, **{"Content-Type": "text/plain"})[0], 415)

    def test_start_rejects_frame_mismatch(self):
        Image.new("RGB", (99, 80)).save(self.frame)
        with self.assertRaisesRegex(ValueError, "不匹配"):
            Session(self.frame, self.meta, self.data)

    def test_identical_image_separate_revisions_and_camera_header(self):
        other_frame, other_meta = capture(file=self.frame, camera_id="3151", geometry="test", destination=self.data)
        other = Session(other_frame, other_meta, self.data)
        digest = self.session.meta["image_sha256"]
        self.assertEqual(other.meta["image_sha256"], digest)
        self.assertEqual(self.post()[0], 200)  # A legacy 3149 browser sends no camera header.
        self.server.session = other
        self.assertEqual(self.request("/api/session")[1]["revision"], 0)
        payload = dict(image_sha256=digest, revision=0, annotations={"lanes": [], "points": []})
        for headers in ({}, {"X-Calibration-Camera": "3149"}):
            self.assertEqual(self.request("/api/annotations", payload, **headers)[0], 409)
        self.assertEqual(self.request("/api/annotations", payload, **{"X-Calibration-Camera": "3151"})[0], 200)
        self.assertEqual(other.current()["annotations"], payload["annotations"])
        self.assertEqual(self.session.current()["annotations"], self.annotations)
        with self.assertRaisesRegex(ValueError, "采集目录"):
            Session(other_frame, self.meta, self.data)
        # A misplaced revision file must not be restored as belonging to another camera.
        name = "revision-00000001.json"
        (other.directory / name).write_bytes((self.session.directory / name).read_bytes())
        with self.assertRaisesRegex(ValueError, "不匹配"):
            other.current()
