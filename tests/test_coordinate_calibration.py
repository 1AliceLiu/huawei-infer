import json
import unittest

import numpy as np

from coordinate_trans.calibration import QuadraticCalibration


PIXELS = [(0, 0), (100, 0), (210, 0), (0, 90), (0, 200), (100, 80)]
META = dict(camera_id="test-camera", frame_size=(240, 210),
            source_crs="synthetic-grid", calibration_id="test-v1")


def ground(pixel):
    x, y = pixel
    return (500000 + 0.3*x + 0.1*y + 0.001*x*y + 0.0002*x*x - 0.0003*y*y,
            6000000 - 0.1*x + 0.2*y - 0.0004*x*y + 0.0003*x*x + 0.0002*y*y)


def fit(pixels=PIXELS, metric=None, **meta):
    return QuadraticCalibration.fit(pixels, metric if metric is not None else list(map(ground, pixels)),
                                    **(META | meta))


class CoordinateCalibrationTests(unittest.TestCase):
    def test_held_out_points_with_six_or_more_controls_and_json_round_trip(self):
        for controls in (PIXELS, PIXELS + [(30, 90), (70, 45)]):
            original = fit(controls)
            restored = QuadraticCalibration.from_dict(json.loads(json.dumps(original.to_dict(), allow_nan=False)))
            self.assertEqual(restored, original)
            for point in [(0, 0), (105, 100), (50.25, 40.125), (16, 140)]:
                np.testing.assert_allclose(restored.transform(point), ground(point), rtol=0, atol=1e-8)

    def test_rejects_extrapolation_and_invalid_pixels(self):
        model = fit()
        for point in [(130, 110), (-1, 0), (240, 0), (0, 210), (1, float("nan")),
                      (float("inf"), 2), (True, 2), ("2", 1), [2], [[5, 3]]]:
            with self.subTest(point=point), self.assertRaises(ValueError):
                model.transform(point)

    def test_subpixel_edge_midpoint_and_nearby_outside_point(self):
        a = (76.76169098457792, 22.75270053675787)
        b = (86.88368509991247, 89.57661381866318)
        model = fit([a, b, (10, 10), (11, 55), (15, 70), (60, 30)])
        x, y = ((v + w) * 0.5 for v, w in zip(a, b))
        np.testing.assert_allclose(model.transform((x, y)), ground((x, y)), rtol=0, atol=1e-8)
        with self.assertRaisesRegex(ValueError, "hull"):
            model.transform((x + 1e-8, y))

    def test_rejects_singular_and_ill_conditioned_layouts(self):
        for pixels in [[(i, 2*i+1) for i in range(6)],
                       [(x, y) for y in (0, 100) for x in (0, 100, 200)],
                       [(0, 0), (100, 0), (200, 0), (0, 100), (100, 100), (200, 100.00000001)]]:
            with self.subTest(pixels=pixels), self.assertRaisesRegex(ValueError, "singular|ill-conditioned"):
                fit(pixels)

    def test_rejects_malformed_correspondences(self):
        for pixels, metric in [(PIXELS[:5], None), (PIXELS, [(1, 2)] * 5),
                               (PIXELS + [PIXELS[0]], None), (PIXELS, [(1, 2)] * 6),
                               (PIXELS, [(i, i) for i in range(6)]),
                               (PIXELS, [(float("nan"), 3)] * 6),
                               (PIXELS[:-1] + [(240, 0)], None)]:
            with self.subTest(pixels=pixels, metric=metric), self.assertRaises(ValueError):
                fit(pixels, metric)

    def test_rejects_invalid_serialized_models(self):
        payload = json.loads(json.dumps(fit().to_dict()))
        for changes in [dict(version=True), dict(version=2), dict(unit="ft"), dict(camera_id=""),
                        dict(source_crs=None), dict(calibration_id=" "), dict(frame_size=[True, 10]),
                        dict(frame_size=[10, 4]), dict(center=[-1, 2]), dict(center=[200, 190]), dict(scale=0),
                        dict(scale=1), dict(scale=float("nan")), dict(coefficients=[[1, 2]]),
                        dict(coefficients=[[0, float("inf")]]*6), dict(pixel_hull=[[0, 0], [1, 0]]),
                        dict(pixel_hull=payload["pixel_hull"][::-1]), dict(features="other")]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                QuadraticCalibration.from_dict(payload | changes)
        with self.assertRaises(ValueError):
            QuadraticCalibration.from_dict({})
