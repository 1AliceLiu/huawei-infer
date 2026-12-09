import json
import unittest
from dataclasses import replace

from coordinate_trans.calibration import QuadraticCalibration
from coordinate_trans.runtime import VehiclePositionRuntime


class CoordinateRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pixels = [(20, 20), (80, 20), (20, 80), (80, 80), (50, 20), (20, 50)]
        # Web Mercator coordinates at longitude 20°, latitude 40°.
        cls.easting = 2226389.8158654715
        cls.northing = 4865942.279503175
        metric = [
            (cls.easting + u - 50 + 0.001 * (v - 50) ** 2,
             cls.northing + v - 50 + 0.001 * (u - 50) * (v - 50))
            for u, v in pixels
        ]
        fitted = QuadraticCalibration.fit(
            pixels, metric, camera_id="camera-a", frame_size=(100, 100),
            source_crs="EPSG:3857", calibration_id="synthetic-v1",
        )
        cls.calibration = QuadraticCalibration.from_dict(json.loads(json.dumps(fitted.to_dict())))

    def runtime(self, **kwargs):
        options = dict(target_crs="EPSG:4326", tracking_epoch=0, clock_domain="video_pts")
        options.update(kwargs)
        return VehiclePositionRuntime(self.calibration, **options)

    def observe(self, runtime, **kwargs):
        sample = dict(camera_id="camera-a", track_id=7, tracking_epoch=0, clock_domain="video_pts",
                      time_seconds=0.25, pixel=(50, 50), frame_size=(100, 100))
        sample.update(kwargs)
        return runtime.observe(**sample)

    def test_pixel_to_projected_metres_to_longitude_latitude(self):
        position = self.observe(self.runtime())
        self.assertEqual((position.camera_id, position.track_id, position.tracking_epoch), ("camera-a", 7, 0))
        self.assertEqual((position.clock_domain, position.time_seconds, position.second), ("video_pts", 0.25, 0))
        self.assertEqual((position.pixel, position.calibration_id), ((50, 50), "synthetic-v1"))
        self.assertEqual((position.source_crs, position.target_crs), ("EPSG:3857", "EPSG:4326"))
        self.assertAlmostEqual(position.easting_m, self.easting, places=7)
        self.assertAlmostEqual(position.northing_m, self.northing, places=7)
        self.assertAlmostEqual(position.longitude, 20, places=10)
        self.assertAlmostEqual(position.latitude, 40, places=10)

    def test_first_sample_for_each_track_per_nonempty_second(self):
        runtime = self.runtime()
        self.assertEqual(self.observe(runtime).second, 0)
        self.assertEqual(self.observe(runtime, track_id=8).second, 0)
        self.assertIsNone(self.observe(runtime, time_seconds=0.999))
        self.assertEqual(self.observe(runtime, time_seconds=1.0).second, 1)
        self.assertEqual(self.observe(runtime, time_seconds=3.5).second, 3)
        self.assertEqual(self.observe(runtime, track_id=8, time_seconds=3.5).second, 3)
        self.assertEqual(runtime._seen, {7, 8})
        self.observe(runtime, track_id=9, time_seconds=4.0)
        self.assertEqual(runtime._seen, {9})

    def test_invalid_pixel_leaves_the_second_available(self):
        runtime = self.runtime()
        for pixel in ((5, 5), (100, 50), (float("nan"), 50)):
            with self.subTest(pixel=pixel), self.assertRaises(ValueError):
                self.observe(runtime, pixel=pixel)
        self.assertEqual(self.observe(runtime, time_seconds=0.5).second, 0)

    def test_runtime_checks_order_and_stream_metadata(self):
        runtime = self.runtime()
        self.observe(runtime, time_seconds=10.5)
        for fields, message in (
            ({"time_seconds": 10.0}, "timestamp order"),
            ({"time_seconds": float("inf")}, "time_seconds"),
            ({"time_seconds": -1}, "time_seconds"),
            ({"time_seconds": True}, "time_seconds"),
            ({"camera_id": "camera-b"}, "camera_id"),
            ({"frame_size": (100, 101)}, "frame_size"),
            ({"tracking_epoch": 1}, "tracking_epoch"),
            ({"clock_domain": "utc"}, "clock_domain"),
            ({"track_id": True}, "track_id"),
            ({"track_id": (1 << 64) - 1}, "track_id"),
        ):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, message):
                self.observe(runtime, **fields)

    def test_clock_epoch_and_camera_are_bound_to_each_instance(self):
        self.observe(self.runtime(), time_seconds=10.5)
        restart = self.runtime(tracking_epoch=1)
        self.assertEqual(self.observe(restart, tracking_epoch=1).second, 0)
        other = VehiclePositionRuntime(
            replace(self.calibration, camera_id="camera-b"),
            target_crs="EPSG:4326", tracking_epoch=0, clock_domain="utc",
        )
        position = self.observe(other, camera_id="camera-b", clock_domain="utc", time_seconds=1_700_000_000.9)
        self.assertEqual((position.camera_id, position.clock_domain, position.second), ("camera-b", "utc", 1_700_000_000))

    def test_requires_two_metre_axes_in_a_projected_source_crs(self):
        for source_crs in (None, "", "LOCAL_GRID", "EPSG:4326", "EPSG:2263", "EPSG:7405"):
            with self.subTest(source_crs=source_crs), self.assertRaisesRegex(ValueError, "source_crs"):
                VehiclePositionRuntime(
                    replace(self.calibration, source_crs=source_crs),
                    target_crs="EPSG:4326", tracking_epoch=0, clock_domain="video_pts",
                )

    def test_requires_two_degree_axes_in_a_geographic_target_crs(self):
        for target_crs in (None, "", "UNKNOWN", "EPSG:3857", "EPSG:4979", "EPSG:4807"):
            with self.subTest(target_crs=target_crs), self.assertRaisesRegex(ValueError, "target_crs"):
                self.runtime(target_crs=target_crs)
