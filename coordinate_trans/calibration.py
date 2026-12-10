"""Fit a forward quadratic from original-frame pixels to metres (E, N)."""

from dataclasses import dataclass, asdict
from math import ulp
from numbers import Integral, Real

import numpy as np


def _numbers(value, name, shape):
    # Checking before float conversion also rejects a boolean mixed into a list of numbers.
    raw = np.asarray(value, dtype=object)
    if (raw.ndim != len(shape) or any(n is not None and n != k for n, k in zip(shape, raw.shape))
            or any(isinstance(x, bool) or not isinstance(x, Real) for x in raw.flat)):
        raise ValueError(f"Invalid {name} shape or coordinate type")
    try:
        result = raw.astype(float)
    except OverflowError as error:
        raise ValueError(f"{name} exceeds float range") from error
    if not np.isfinite(result).all():
        raise ValueError(f"{name} must be finite")
    return result


def _size(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(not isinstance(v, Integral) or isinstance(v, bool) or not 2 <= v <= 32768
                   for v in value)):
        raise ValueError("frame_size must be (width, height) in pixels, each in [2, 32768]")
    return tuple(map(int, value))


def _in_frame(points, size):
    if (points < 0).any() or (points >= size).any():
        raise ValueError("Pixel lies outside the calibrated frame")


def _cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _hull(points):
    ordered = sorted(set(map(tuple, points.tolist())))

    def half(vertices):
        chain = []
        for vertex in vertices:
            while len(chain) >= 2 and _cross(chain[-2], chain[-1], vertex) <= 0:
                chain.pop()
            chain.append(vertex)
        return chain[:-1]

    return tuple(half(ordered) + half(reversed(ordered)))


def _outside(point, hull):
    for a, b in zip(hull, hull[1:] + hull[:1]):
        # A rounded subpixel midpoint can fall a few coordinate ULPs beyond its edge.
        edge_size = abs(b[0] - a[0]) + abs(b[1] - a[1])
        tolerance = 8 * ulp(max(*a, *b, *point)) * edge_size
        if _cross(a, b, point) < -tolerance:
            return True
    return False


def _terms(u, v):
    return np.stack((np.ones_like(u), u, v, u * u, v * v, u * v), axis=-1)


@dataclass(frozen=True)
class QuadraticCalibration:
    camera_id: str
    frame_size: tuple
    source_crs: str
    calibration_id: str
    center: tuple
    scale: float
    coefficients: tuple
    pixel_hull: tuple

    def __post_init__(self):
        for name in ("camera_id", "source_crs", "calibration_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a nonempty string")
        size = _size(self.frame_size)
        center = _numbers(self.center, "center", (2,))
        _in_frame(center, size)
        scale = float(_numbers(self.scale, "scale", ()))
        if not 0 < scale <= max(size):
            raise ValueError("Invalid normalization scale")
        coeff = _numbers(self.coefficients, "coefficients", (6, 2))
        vertices = _numbers(self.pixel_hull, "pixel_hull", (None, 2))
        _in_frame(vertices, size)
        hull = _hull(vertices)
        if len(hull) < 3 or tuple(map(tuple, vertices.tolist())) != hull:
            raise ValueError("pixel_hull must be an ordered, convex, nondegenerate polygon")
        if _outside(center, hull):
            raise ValueError("Normalization center lies outside the control point hull")
        span = np.ptp(vertices, axis=0).max()
        if scale != span:
            raise ValueError("Normalization scale does not match the control point span")
        object.__setattr__(self, "frame_size", size)
        object.__setattr__(self, "center", tuple(center.tolist()))
        object.__setattr__(self, "scale", scale)
        object.__setattr__(self, "coefficients", tuple(map(tuple, coeff.tolist())))
        object.__setattr__(self, "pixel_hull", hull)

    @classmethod
    def fit(cls, pixel_points, metric_points, *, camera_id, frame_size, source_crs, calibration_id):
        size = _size(frame_size)
        pixels = _numbers(pixel_points, "pixel_points", (None, 2))
        metric = _numbers(metric_points, "metric_points", (len(pixels), 2))
        if len(pixels) < 6:
            raise ValueError("At least six corresponding control points are required")
        _in_frame(pixels, size)
        for name, points in (("pixel", pixels), ("metric", metric)):
            if len(np.unique(points, axis=0)) != len(points):
                raise ValueError(f"Duplicate {name} control point")
        center = pixels.mean(axis=0)
        scale = np.ptp(pixels, axis=0).max()
        design = _terms(*((pixels - center) / scale).T)
        # Centre projected metres so a large grid offset does not dominate the fit.
        origin = metric[0]
        with np.errstate(over="raise", invalid="raise"):
            try:
                relative = metric - origin
                if np.linalg.matrix_rank(relative) < 2:
                    raise ValueError("Metric control points must span a road surface")
                coeff, _, rank, singular = np.linalg.lstsq(design, relative, rcond=None)
                if rank < 6 or singular[-1] < singular[0] / 1e8:
                    raise ValueError("Quadratic control point layout is singular or ill-conditioned")
                coeff[0] += origin
            except (FloatingPointError, np.linalg.LinAlgError) as error:
                raise ValueError("Control points exceed numerical limits") from error
        return cls(camera_id, size, source_crs, calibration_id, center, scale, coeff, _hull(pixels))

    def transform(self, pixel):
        point = _numbers(pixel, "pixel", (2,))
        _in_frame(point, self.frame_size)
        if _outside(point, self.pixel_hull):
            raise ValueError("Pixel lies outside the control point hull")
        with np.errstate(over="ignore", invalid="ignore"):
            result = _terms(*((point - self.center) / self.scale)) @ self.coefficients
        if not np.isfinite(result).all():
            raise ValueError("Transformed coordinates exceed float range")
        return tuple(result.tolist())

    def to_dict(self):
        return dict(version=1, unit="m", **asdict(self))

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Expected a calibration JSON object")
        values = data.copy()
        version = values.pop("version", None)
        if type(version) is not int or version != 1 or values.pop("unit", None) != "m":
            raise ValueError("Expected calibration version 1 with metre unit 'm'")
        try:
            return cls(**values)
        except TypeError as error:
            raise ValueError("Invalid calibration fields") from error
