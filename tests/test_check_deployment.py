import hashlib
import json
from pathlib import Path
import socket
import tempfile
import unittest

from region_calibration import camera_key
from scripts.check_deployment import check_deployment, check_ports


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "infer"
        self.root.mkdir()
        for name in ["config", "models", "runtime", "data", "deploy/deepstream"]:
            (self.root / name).mkdir(parents=True)
        production_config = Path(self.temporary.name) / "production"
        production_config.mkdir()
        (production_config / "sources.txt").write_text("rtsp://production-camera/live\n")
        self.url = "rtsp://isolated-gateway/camera-1"
        (self.root / "config/sources.txt").write_text(self.url + "\n")
        calibration = {"frame_size": [1920, 1080], "roi": [[0, 0], [1, 0], [1, 1], [0, 1]],
                       "line": [[0, .5], [1, .5]], "direction": [[.5, .2], [.5, .8]]}
        (self.root / "config/calibration_base.json").write_text(json.dumps({camera_key(self.url, None): calibration}))
        (self.root / "config/calibration_overrides.json").write_text("{}")
        models = {"best_b10.engine": b"test-engine", "classes.json": b'{"0":"car"}'}
        for name, body in models.items():
            (self.root / "models" / name).write_bytes(body)
        (self.root / "models/manifest.json").write_text(json.dumps({name: {"sha256": hashlib.sha256(body).hexdigest()} for name, body in models.items()}))
        (self.root / "deploy/deepstream/primary.txt").write_text("[property]\ninterval=0\n")
        worker = {"command": ["python3", "deepstream_worker.py", "--sources-file", "/config/sources.txt",
                              "--calibration-file", "/config/calibration_base.json", "--calibration-overrides", "/config/calibration_overrides.json",
                              "--calibration-writable", "/runtime/camera_regions.json", "--events-db", "/data/events.sqlite3"],
                  "deploy": {"resources": {"reservations": {"devices": [{"device_ids": ["2"]}]}}},
                  "volumes": [{"type": "bind", "source": str(self.root / name), "target": target, "read_only": readonly}
                              for name, target, readonly in [("config", "/config", True), ("models", "/app/models", True),
                                                             ("runtime", "/runtime", False), ("data", "/data", False)]],
                  "ports": [{"host_ip": "127.0.0.1", "target": 8000 + i, "published": str(18196 + i), "protocol": "tcp"} for i in range(3)]}
        self.config = {"name": "huawei-infer", "services": {"worker": worker}}
        self.worker = worker
        self.production = {"Config": {"Cmd": ["python3", "deepstream_worker.py", "--sources-file", "/config/sources.txt"]},
                           "Mounts": [{"Source": str(production_config), "Destination": "/config"}],
                           "HostConfig": {"DeviceRequests": [{"DeviceIDs": ["3"]}],
                                          "PortBindings": {"8000/tcp": [{"HostPort": "18096"}]}}}

    def check(self, raw_relay=False):
        return check_deployment(self.root, self.config, self.production, raw_relay=raw_relay)

    def test_isolated_raw_relay_with_matching_geometry_passes(self):
        self.assertEqual(self.check()["sources"], 1)

    def test_same_camera_host_even_different_channel_or_credentials_is_rejected(self):
        (self.root / "config/sources.txt").write_text("rtsp://other:password@production-camera:8554/different-channel\n")
        with self.assertRaisesRegex(ValueError, "production camera/NVR"):
            self.check()

    def test_production_http_preview_is_rejected(self):
        (self.root / "config/sources.txt").write_text("http://raw-relay:18096/stream/0\n")
        with self.assertRaisesRegex(ValueError, "raw RTSP"):
            self.check()

    def test_repeated_source_flag_cannot_override_checked_input(self):
        original = self.worker["command"].copy()
        for extra in [["--sources-file", "/config/production.txt"],
                      ["--sources-file=/config/production.txt"], ["--sources-f", "/config/production.txt"]]:
            with self.subTest(extra=extra):
                self.worker["command"] = original + extra
                with self.assertRaisesRegex(ValueError, "exactly once"):
                    self.check()

    def test_trailing_dot_does_not_hide_production_host(self):
        (self.root / "config/sources.txt").write_text("rtsp://PRODUCTION-CAMERA./live\n")
        with self.assertRaisesRegex(ValueError, "production camera/NVR"):
            self.check()

    def test_all_gpu_production_assignment_cannot_pass(self):
        self.production["HostConfig"]["DeviceRequests"] = [{"Count": -1, "DeviceIDs": None}]
        with self.assertRaisesRegex(ValueError, "Cannot prove production GPU isolation"):
            self.check()

    def test_old_camera_key_cannot_silently_lose_roi_after_relay_change(self):
        (self.root / "config/sources.txt").write_text("rtsp://isolated-gateway/camera-2\n")
        with self.assertRaisesRegex(ValueError, "remap camera keys"):
            self.check()

    def test_gpu_and_port_collisions_are_rejected(self):
        self.worker["deploy"]["resources"]["reservations"]["devices"][0]["device_ids"] = ["3"]
        with self.assertRaisesRegex(ValueError, "GPU 2"):
            self.check()
        self.worker["deploy"]["resources"]["reservations"]["devices"][0]["device_ids"] = ["2"]
        self.worker["ports"][0]["published"] = "18096"
        with self.assertRaisesRegex(ValueError, "outside the production ports"):
            self.check()

    def test_production_mount_is_rejected(self):
        self.worker["volumes"][0]["source"] = self.production["Mounts"][0]["Source"]
        with self.assertRaisesRegex(ValueError, "inside this repository"):
            self.check()

    def test_writable_mount_cannot_overlap_any_production_mount(self):
        original = self.production["Mounts"].copy()
        for name in ("runtime", "data"):
            path = self.root / name
            for source in (path, path.parent, path / "nested"):
                with self.subTest(name=name, source=source):
                    self.production["Mounts"] = original + [
                        {"Source": str(source), "Destination": "/production", "RW": False}]
                    with self.assertRaisesRegex(ValueError, "overlap production mounts"):
                        self.check()

    def test_input_cannot_escape_its_mount(self):
        command = self.worker["command"]
        command[command.index("--sources-file") + 1] = "/config/../../production/sources.txt"
        with self.assertRaisesRegex(ValueError, "escapes its bind mount"):
            self.check()

    def test_actual_write_paths_must_use_persistent_writable_mounts(self):
        command = self.worker["command"]
        command[command.index("--events-db") + 1] = "/tmp/events.sqlite3"
        with self.assertRaisesRegex(ValueError, "writable /data"):
            self.check()
        command[command.index("--events-db") + 1] = "/data/events.sqlite3"
        command[command.index("--calibration-writable") + 1] = "/config/camera_regions.json"
        with self.assertRaisesRegex(ValueError, "writable /runtime"):
            self.check()

    def test_readonly_runtime_and_shared_data_directory_are_rejected(self):
        self.worker["volumes"][2]["read_only"] = True
        with self.assertRaisesRegex(ValueError, "remain writable"):
            self.check()
        self.worker["volumes"][2]["read_only"] = False
        self.worker["volumes"][3]["source"] = self.worker["volumes"][2]["source"]
        with self.assertRaisesRegex(ValueError, "separate directories"):
            self.check()

    def test_model_corruption_and_detector_skipping_are_rejected(self):
        (self.root / "models/best_b10.engine").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "manifest verification"):
            self.check()
        (self.root / "models/best_b10.engine").write_bytes(b"test-engine")
        (self.root / "deploy/deepstream/primary.txt").write_text("[property]\ninterval=1\n")
        with self.assertRaisesRegex(ValueError, "interval must be 0"):
            self.check()

    def test_empty_manifest_cannot_pass(self):
        (self.root / "models/manifest.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "must include"):
            self.check()

    def relay(self, source="rtsp://production-camera/live"):
        route = "rtsp://raw-relay:8554/camera-1"
        (self.root / "config/raw-relay.json").write_text(json.dumps({"paths": {
            "camera-1": {"source": source, "sourceOnDemand": True}}}))
        (self.root / "config/sources.txt").write_text(route + "\n")
        calibration = next(iter(json.loads((self.root / "config/calibration_base.json").read_text()).values()))
        (self.root / "config/calibration_base.json").write_text(json.dumps({camera_key(route, None): calibration}))
        return route

    def test_local_relay_cannot_hide_a_second_production_upstream_subscription(self):
        self.relay()
        with self.assertRaisesRegex(ValueError, "raw-relay upstream shares production"):
            self.check()

    def test_configured_shared_network_does_not_prove_runtime_source_sharing(self):
        route = self.relay()
        production_sources = Path(self.production["Mounts"][0]["Source"]) / "sources.txt"
        production_sources.write_text(route + "\n")
        self.production["NetworkSettings"] = {"Networks": {"huawei-infer-raw": {}}}
        with self.assertRaisesRegex(ValueError, "raw-relay upstream shares production"):
            self.check(raw_relay=True)

    def test_relay_with_independent_raw_upstream_can_pass(self):
        self.relay("rtsp://dedicated-camera/live")
        self.assertEqual(self.check()["sources"], 1)

    def test_raw_relay_mode_rejects_container_aliases_and_ips(self):
        for host in ["raw-relay.", "huawei-infer-raw-relay-raw-relay-1", "172.30.0.2"]:
            with self.subTest(host=host):
                self.relay("rtsp://dedicated-camera/live")
                (self.root / "config/sources.txt").write_text("rtsp://" + host + ":8554/camera-1\n")
                with self.assertRaisesRegex(ValueError, "canonical"):
                    self.check(raw_relay=True)

    def test_missing_on_demand_or_http_origin_is_rejected(self):
        self.relay("http://production-camera:18096/stream/0")
        with self.assertRaisesRegex(ValueError, "original RTSP"):
            self.check()
        self.relay()
        p = self.root / "config/raw-relay.json"
        data = json.loads(p.read_text())
        data["paths"]["camera-1"]["sourceOnDemand"] = False
        p.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "on-demand"):
            self.check()

    def test_shared_capture_requires_live_proof_and_preserves_original_calibration_key(self):
        route = self.relay()
        original = "rtsp://production-camera/live"
        calibration = next(iter(json.loads((self.root / "config/calibration_base.json").read_text()).values()))
        (self.root / "config/calibration_base.json").write_text(json.dumps({camera_key(original, None): calibration}))
        mapping = self.root / "config/identity-map.json"
        mapping.write_text(json.dumps({route: original}))
        self.worker["command"] += ["--source-map", "/config/identity-map.json"]
        (Path(self.production["Mounts"][0]["Source"]) / "sources.txt").write_text(route + "\n")
        with self.assertRaisesRegex(ValueError, "shares production"):
            check_deployment(self.root, self.config, self.production, raw_relay=True)
        result = check_deployment(self.root, self.config, self.production, raw_relay=True,
                                  verified_shared_paths=frozenset({"camera-1"}))
        self.assertEqual(result["sources"], 1)
        mapping.write_text(json.dumps({route: "rtsp://another-camera/live"}))
        with self.assertRaisesRegex(ValueError, "identity must match"):
            check_deployment(self.root, self.config, self.production, raw_relay=True,
                             verified_shared_paths=frozenset({"camera-1"}))

    def test_port_occupied_is_an_error(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            with self.assertRaises(OSError):
                check_ports([{"host_ip": "127.0.0.1", "published": listener.getsockname()[1]}])


if __name__ == "__main__":
    unittest.main()
