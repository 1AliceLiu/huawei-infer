from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from PIL import Image

from calibration_stage1.capture import capture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.original = self.root / "original.jpg"
        Image.new("RGB", (40, 60)).save(self.original)

    def test_http_preserves_bytes_and_strips_source_secrets(self):
        raw = self.original.read_bytes()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(raw)
            def log_message(self, *args):
                pass
        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/private-path?token=example"
        frame, metadata = capture(url=url, geometry="native", destination=self.root)
        meta = json.loads(metadata.read_bytes())
        self.assertEqual(frame.read_bytes(), raw)
        self.assertEqual(meta["source_ref"], "http://127.0.0.1")
        self.assertIsNone(meta["captured_at"])
        self.assertEqual(meta["source_kind"], "http_original_frame")
        self.assertNotIn("private-path", metadata.read_text())
        self.assertNotIn("token=", metadata.read_text())

    def test_repeated_import_keeps_both_captures(self):
        args = dict(file=self.original, geometry="native", destination=self.root,
                    captured_at="2026-12-09T09:30:00+08:00")
        a, _ = capture(**args)
        b, metadata = capture(**args)
        self.assertNotEqual(a, b)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertEqual(json.loads(metadata.read_bytes())["frame_size"], [40, 60])

    def test_rejects_invalid_images_protocol_and_timestamp(self):
        with self.assertRaises(ValueError):
            capture(url="rtsp://invalid/", geometry="native", destination=self.root)
        with self.assertRaises(ValueError):
            capture(file=self.original, geometry="native", captured_at="2026-12-09", destination=self.root)
        img = Image.new("RGB", (40, 60))
        exif = Image.Exif()
        exif[274] = 6
        img.save(self.original, exif=exif)
        with self.assertRaisesRegex(ValueError, "EXIF"):
            capture(file=self.original, geometry="native", destination=self.root)
        self.original.write_bytes(b"not an image")
        with self.assertRaises(OSError):
            capture(file=self.original, geometry="native", destination=self.root)

    def test_camera_directory_isolation_and_legacy_destination(self):
        args = dict(file=self.original, geometry="native", destination=self.root)
        frame, meta = capture(**args)
        self.assertEqual(frame.parent.parent, self.root)
        self.assertEqual(json.loads(meta.read_bytes())["camera_id"], "3149")
        other, meta = capture(**args, camera_id="T3151")
        self.assertEqual(other.parent.parent, self.root / "T3151")
        self.assertEqual(json.loads(meta.read_bytes())["camera_id"], "T3151")
        with self.assertRaisesRegex(ValueError, "大小写"):
            capture(**args, camera_id="t3151")

    def test_camera_id_rejected_before_input_or_destination_access(self):
        for bad in ("../3149", "/absolute", "NUL", "COM9", "LPT1", ".", "3151.", "a:b", "a/b", "a b",
                    "a"*65, "", None):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "相机编号"):
                capture(file=self.root/"does-not-exist", geometry="native", camera_id=bad, destination=self.root)
