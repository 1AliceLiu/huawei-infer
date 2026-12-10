import copy
import hashlib
import subprocess
from unittest.mock import patch
import json
from pathlib import Path
import tempfile
import unittest
from region_calibration import camera_key, load_source_map
from scripts.check_deployment import shared_capture_paths, verified_offline_paths


class SourceIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "map.json"
        self.transport = "rtsp://raw-relay:8554/camera-01"
        self.original = "rtsp://original-gateway/channel-01"

    def test_transport_changes_but_camera_id_stays_the_same(self):
        self.path.write_text(json.dumps({self.transport: self.original}))
        identities = load_source_map(self.path, [self.transport])
        self.assertEqual(camera_key(identities[self.transport], None), camera_key(self.original, None))
        self.assertNotEqual(camera_key(self.transport, None), camera_key(self.original, None))
        self.assertEqual(load_source_map(None, [self.original]), {self.original: self.original})

    def test_duplicate_json_keys_are_rejected(self):
        self.path.write_text('{"'+self.transport+'":"first","'+self.transport+'":"second"}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            load_source_map(self.path, [self.transport])

    def test_missing_or_reused_or_invalid_identities_are_rejected(self):
        urls = [self.transport, "rtsp://raw-relay:8554/camera-02"]
        for data in [{}, [], {urls[0]: self.original}, {u: self.original for u in urls},
                     {u: 7 for u in urls}, {u: " " for u in urls}]:
            with self.subTest(data=data):
                self.path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    load_source_map(self.path, urls)


class ReaderProofTests(unittest.TestCase):
    def setUp(self):
        self.production = {"State": {"Status": "running", "Health": {"Status": "healthy"}},
                           "Config": {"Cmd": ["python3", "deepstream_worker.py", "--source-map", "/config/map.json"]},
                           "NetworkSettings": {"Networks": {"huawei-infer-raw": {"IPAddress": "192.168.16.3"}}}}
        self.paths = [{"name": "camera-01", "available": True, "readers": [{"type": "rtspSession", "id": "s1"}]}]
        self.sessions = [{"id": "s1", "path": "camera-01", "state": "read", "remoteAddr": "192.168.16.3:40000"}]

    def test_real_reader_on_online_route_is_required(self):
        self.assertEqual(shared_capture_paths(self.production, self.paths, self.sessions), {"camera-01"})
        self.assertEqual(shared_capture_paths(self.production, self.paths, []), set())

    def test_configuration_and_network_membership_alone_do_not_pass(self):
        self.assertEqual(shared_capture_paths(self.production, [], []), set())
        self.production["Config"]["Cmd"] = ["python3", "deepstream_worker.py"]
        self.assertEqual(shared_capture_paths(self.production, self.paths, self.sessions), set())

    def test_other_container_or_other_route_or_publisher_is_rejected(self):
        for field, value in [("remoteAddr", "192.168.16.4:40000"), ("path", "camera-02"), ("state", "publish")]:
            sample = copy.deepcopy(self.sessions)
            sample[0][field] = value
            self.assertEqual(shared_capture_paths(self.production, self.paths, sample), set())
        self.paths[0]["available"] = False
        self.assertEqual(shared_capture_paths(self.production, self.paths, self.sessions), set())


class OfflineProofTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = self.root / "config"
        config.mkdir()
        self.url = "rtsp://raw-relay:8554/camera-03"
        self.files = [config / "sources.txt", config / "map.json"]
        self.files[0].write_text(self.url + "\n")
        self.files[1].write_text(json.dumps({self.url: "rtsp://original/offline"}))
        self.digests = [hashlib.sha256(f.read_bytes()).hexdigest() for f in self.files]
        self.prod = {"Id": "container", "Image": "reviewed-image", "State": {"StartedAt": "2099-01-01T00:00:00Z"},
                     "Config": {"Cmd": ["python3", "worker.py", "--sources-file", "/config/sources.txt", "--source-map", "/config/map.json"]},
                     "Mounts": [{"Source": str(config), "Destination": "/config", "RW": False}]}
        proof = {"image": self.prod["Image"], "command": self.prod["Config"]["Cmd"],
                 "entrypoint": None, "user": None, "source_count": 1,
                 "files": {str(f): d for f, d in zip(self.files, self.digests)}}
        (config / "shared-capture-proof.json").write_text(json.dumps(proof))
        self.paths = [{"name": "camera-03", "available": False}]
        self.readback = patch("scripts.check_deployment.subprocess.run", return_value=subprocess.CompletedProcess([], 0, " ".join(self.digests)))
        self.readback.start()
        self.addCleanup(self.readback.stop)

    def check(self):
        return verified_offline_paths(self.root, self.prod, self.paths, {"camera-01"})

    def test_offline_requires_fixed_runtime_and_container_readback(self):
        self.assertEqual(self.check(), {"camera-03"})
        self.assertEqual(verified_offline_paths(self.root, self.prod, self.paths, set()), set())
        with patch("scripts.check_deployment.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "wrong")):
            with self.assertRaisesRegex(ValueError, "readback"):
                self.check()

    def test_changed_image_command_or_files_are_rejected(self):
        for field in ["image", "command", "content", "time"]:
            with self.subTest(field=field):
                old = copy.deepcopy(self.prod)
                original = self.files[0].read_bytes()
                if field == "image": self.prod["Image"] = "other-image"
                if field == "command": self.prod["Config"]["Cmd"].append("--other")
                if field == "content": self.files[0].write_text("rtsp://direct-camera/source")
                if field == "time": self.prod["State"]["StartedAt"] = "2000-01-01T00:00:00Z"
                with self.assertRaises(ValueError): self.check()
                self.prod = old
                self.files[0].write_bytes(original)

    def test_available_source_without_real_reader_does_not_use_offline_exception(self):
        self.paths[0]["available"] = True
        self.assertEqual(self.check(), set())
        del self.paths[0]["available"]
        self.assertEqual(self.check(), set())


if __name__ == "__main__":
    unittest.main()
