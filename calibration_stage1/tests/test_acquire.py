from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import sys
import unittest
from unittest.mock import Mock, patch

from calibration_stage1 import acquire_3149 as acquire


ROW = {"camera_name": "T3149", "camera_id": "camera-key", "status": "active", "last_frame_age_s": 0.5}
BASE = "http://worker.example.invalid"


class AcquireTests(unittest.TestCase):
    def test_invalid_worker_base_rejected_before_network_io(self):
        for url in ("file:///local", "ftp://worker.invalid", "rtsp://worker.invalid",
                    "http:///path", BASE + "?x=1", BASE + "#fragment"):
            with (self.subTest(url=url), patch.object(acquire, "build_opener") as opener,
                  patch.object(sys, "argv", ["acquire_3149.py", "--base-url", url]),
                  self.assertRaisesRegex(ValueError, "HTTP")):
                acquire.main()
            opener.assert_not_called()

    def run_acquire(self, before, after=None, *, camera=None, preview=b"x"*131072, raw_error=None):
        statuses = iter([before, before if after is None else after])
        self.stream = BytesIO(preview)
        self.calls = []

        def open_endpoint(url, timeout):
            self.calls.append(url)
            if url == BASE + "/api/traffic/cameras":
                return BytesIO(json.dumps({"cameras": next(statuses)}).encode())
            self.assertEqual(url, BASE + "/stream/1")
            return self.stream

        def raw(*, url, geometry, camera_id):
            self.assertFalse(self.stream.closed)
            self.assertEqual(url, BASE + "/calibration-frame/1")
            self.assertEqual(camera_id, camera or "3149")
            if raw_error:
                raise raw_error
            return "frame.jpg", "metadata.json"

        self.raw = Mock(side_effect=raw)
        opener = Mock()
        opener.open.side_effect = open_endpoint
        output = StringIO()
        argv = ["acquire_3149.py", "--base-url", BASE]
        if camera is not None:
            argv.extend(["--camera-id", camera])
        with (patch.object(acquire, "build_opener", return_value=opener),
              patch.object(acquire, "capture", self.raw),
              patch.object(sys, "argv", argv),
              redirect_stdout(output)):
            acquire.main()
        return json.loads(output.getvalue())

    def test_unique_fresh_target_then_clean_endpoint_while_preview_is_open(self):
        rows = [{"camera_name": "other"}, ROW]
        out = self.run_acquire(rows)
        self.assertEqual(out["worker_index"], 1)
        self.assertEqual(out["camera_name"], "T3149")
        self.assertEqual(self.calls, [BASE + "/api/traffic/cameras", BASE + "/stream/1", BASE + "/api/traffic/cameras"])
        self.raw.assert_called_once()
        self.assertTrue(self.stream.closed)

    def test_missing_duplicate_or_stale_source_never_opens_preview(self):
        for rows in [[], [ROW, ROW | {"camera_name": "3149"}], [ROW | {"status": "offline"}],
                     [ROW | {"last_frame_age_s": None}], [ROW | {"last_frame_age_s": 3.01}],
                     [ROW | {"last_frame_age_s": True}], [ROW | {"camera_id": ""}]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.run_acquire(rows)
            self.assertEqual(self.calls, [BASE + "/api/traffic/cameras"])
            self.raw.assert_not_called()

    def test_full_camera_number_only_including_known_prefixes(self):
        rows = [ROW, ROW | {"camera_name": "T3151", "camera_id": "other-key"}]
        for camera in ("3151", "cam3151", "T3151"):
            with self.subTest(camera=camera):
                self.assertEqual(self.run_acquire(rows, camera=camera)["camera_name"], "T3151")
        for camera in ("cam31151", "151", "T03151"):
            with self.subTest(camera=camera), self.assertRaisesRegex(ValueError, "exactly one"):
                self.run_acquire(rows, camera=camera)
            self.raw.assert_not_called()

    def test_drift_or_stale_second_lookup_closes_stream_without_capture(self):
        other = {"camera_name": "other"}
        for after in [[ROW, other], [other, ROW | {"camera_id": "another-key"}],
                      [other, ROW | {"last_frame_age_s": 4.0}]]:
            with self.subTest(after=after), self.assertRaises(ValueError):
                self.run_acquire([other, ROW], after)
            self.assertTrue(self.stream.closed)
            self.raw.assert_not_called()

    def test_missing_preview_or_raw_frame_closes_subscription(self):
        rows = [{"camera_name": "other"}, ROW]
        with self.assertRaises(ValueError):
            self.run_acquire(rows, preview=b"short first chunk")
        self.assertTrue(self.stream.closed)
        self.raw.assert_not_called()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.run_acquire(rows, raw_error=ValueError("raw frame unavailable"))
        self.assertTrue(self.stream.closed)
        self.raw.assert_called_once()
