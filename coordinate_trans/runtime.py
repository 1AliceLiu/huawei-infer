"""Convert ordered vehicle observations to one position per track per second."""

from dataclasses import dataclass
from math import floor, isclose, isfinite, radians
from numbers import Integral, Real
from typing import Literal

from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError

from .calibration import QuadraticCalibration


@dataclass(frozen=True, slots=True)
class VehiclePosition:
    camera_id: str
    track_id: int
    tracking_epoch: int
    clock_domain: Literal["video_pts", "utc"]
    time_seconds: float
    second: int
    pixel: tuple[float, float]
    calibration_id: str
    source_crs: str
    target_crs: str
    easting_m: float
    northing_m: float
    longitude: float
    latitude: float


class VehiclePositionRuntime:
    """Consume a single camera/epoch's observations in timestamp order."""

    def __init__(
        self,
        calibration: QuadraticCalibration,
        *,
        target_crs: str,
        tracking_epoch: int,
        clock_domain: Literal["video_pts", "utc"],
    ):
        if not isinstance(calibration, QuadraticCalibration):
            raise TypeError("calibration must be a QuadraticCalibration")
        if type(tracking_epoch) is not int or tracking_epoch < 0:
            raise ValueError("tracking_epoch must be a nonnegative integer")
        if clock_domain not in ("video_pts", "utc"):
            raise ValueError("clock_domain must be 'video_pts' or 'utc'")
        if not isinstance(target_crs, str) or not target_crs.strip():
            raise ValueError("target_crs is required")

        try:
            source = CRS.from_user_input(calibration.source_crs)
        except CRSError as error:
            raise ValueError("source_crs must identify a projected CRS, not an unknown local grid") from error
        try:
            target = CRS.from_user_input(target_crs)
        except CRSError as error:
            raise ValueError("target_crs must identify a geographic CRS") from error
        source_axes = source.axis_info
        target_axes = target.axis_info
        if (not source.is_projected or {axis.direction for axis in source_axes} != {"east", "north"}
                or len(source_axes) != 2 or any(axis.unit_conversion_factor != 1 for axis in source_axes)):
            raise ValueError("source_crs must be a 2D projected CRS with easting/northing axes in metres")
        if (not target.is_geographic or {axis.direction for axis in target_axes} != {"east", "north"}
                or len(target_axes) != 2
                or any(not isclose(axis.unit_conversion_factor, radians(1)) for axis in target_axes)):
            raise ValueError("target_crs must be a 2D geographic CRS with longitude/latitude axes in degrees")

        self._calibration = calibration
        self._target_crs = target_crs
        self._tracking_epoch = tracking_epoch
        self._clock_domain = clock_domain
        self._transformer = Transformer.from_crs(source, target, always_xy=True, allow_ballpark=False, only_best=True)
        self._last_time = -1.0
        self._seen: set[int] = set()

    def observe(
        self,
        *,
        camera_id: str,
        track_id: int,
        tracking_epoch: int,
        clock_domain: Literal["video_pts", "utc"],
        time_seconds: float,
        pixel: tuple[float, float],
        frame_size: tuple[int, int],
    ) -> VehiclePosition | None:
        """Return the first successful position in a second, or None for a duplicate."""
        if camera_id != self._calibration.camera_id:
            raise ValueError("camera_id does not match the calibration")
        if type(tracking_epoch) is not int or tracking_epoch != self._tracking_epoch:
            raise ValueError("tracking_epoch does not match the runtime")
        if clock_domain != self._clock_domain:
            raise ValueError("clock_domain does not match the runtime")
        if (not isinstance(frame_size, (list, tuple))
                or any(isinstance(n, bool) or not isinstance(n, Integral) for n in frame_size)
                or tuple(frame_size) != self._calibration.frame_size):
            raise ValueError("frame_size does not match the original calibrated frame")
        if isinstance(track_id, bool) or not isinstance(track_id, Integral) or not 0 <= track_id < (1 << 64) - 1:
            raise ValueError("track_id must be a valid tracked vehicle ID")
        if isinstance(time_seconds, bool) or not isinstance(time_seconds, Real):
            raise ValueError("time_seconds must be a finite nonnegative number")
        try:
            timestamp = float(time_seconds)
        except OverflowError as error:
            raise ValueError("time_seconds exceeds float range") from error
        if not isfinite(timestamp) or timestamp < 0:
            raise ValueError("time_seconds must be a finite nonnegative number")
        if timestamp < self._last_time:
            raise ValueError("Observations must be in nondecreasing timestamp order")

        second = floor(timestamp)
        same_second = second == floor(self._last_time)
        if same_second and track_id in self._seen:
            self._last_time = timestamp
            return None

        easting, northing = self._calibration.transform(pixel)
        lon, lat = self._transformer.transform(easting, northing, errcheck=True)
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("Transformed longitude or latitude is outside its valid range")
        position = VehiclePosition(
            camera_id, int(track_id), self._tracking_epoch, self._clock_domain, timestamp, second,
            (float(pixel[0]), float(pixel[1])), self._calibration.calibration_id,
            self._calibration.source_crs, self._target_crs, easting, northing, lon, lat,
        )
        if not same_second:
            self._seen.clear()
        self._seen.add(position.track_id)
        self._last_time = timestamp
        return position
