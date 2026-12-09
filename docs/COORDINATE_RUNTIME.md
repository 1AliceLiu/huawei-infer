# 车辆逐秒坐标转换

运行模块接收上游跟踪器给出的车辆路面像素点，使用同一相机的二次标定计算投影平面坐标，再转换为经纬度。此流程依赖固定相机、同一画面裁切和分辨率、近似平坦的路面，以及在标定与运行时一致的车辆取点定义。

## 调用

在项目根目录执行 `python -m pip install -r coordinate_trans/requirements.txt`。使用现场测绘资料给出的源 CRS 制作 [阶段一标定文件](COORDINATE_CALIBRATION.md)，并确定接收方要求的目标 CRS。下面的 `calibration_path`、`target_crs` 及观测参数均由调用方提供。

```python
import json
from dataclasses import asdict
from pathlib import Path

from coordinate_trans.calibration import QuadraticCalibration
from coordinate_trans.runtime import VehiclePositionRuntime

calibration = QuadraticCalibration.from_dict(
    json.loads(Path(calibration_path).read_text(encoding="utf-8"))
)
runtime = VehiclePositionRuntime(
    calibration,
    target_crs=target_crs,
    tracking_epoch=tracking_epoch,
    clock_domain="video_pts",
)

# 每个有车辆像素点的观测调用一次。
position = runtime.observe(
    camera_id=camera_id,
    track_id=track_id,
    tracking_epoch=tracking_epoch,
    clock_domain="video_pts",
    time_seconds=video_pts_seconds,
    pixel=(u, v),
    frame_size=(width, height),
)
if position is not None:
    record = asdict(position)
```

- `pixel` 使用标定对应的原始图像坐标，`u` 向右、`v` 向下。上游先将缩放或裁切后的点映射回原始画面，并提供原始 `(width, height)`。
- `track_id` 使用上游在当前相机和跟踪会话内唯一的非负整数 ID。无跟踪 ID 的检测应在上游过滤，模块拒绝 DeepStream 的 `2**64 - 1` 无跟踪标记。
- `clock_domain="video_pts"` 时，`time_seconds` 是已经换算为秒的视频 PTS。用采集时间时，构造和观测均传入 `clock_domain="utc"`，并使用 UTC Unix 秒。调用方以单线程、同一时钟及非降序时间提交同一实例的观测，同一帧内各车可使用相同时间。
- 每个相机和跟踪会话使用一个实例。断流导致跟踪重置、播放跳回或切换 PTS 基准时，更新 `tracking_epoch` 并创建新实例。运行状态只保留当前已接受秒桶的已输出车辆 ID。
- `[n, n+1)` 内每辆车第一个转换成功的观测返回 `VehiclePosition`。记录保留实际观测秒 `time_seconds` 和整数秒桶 `second`。同车同秒后续观测返回 `None`。丢帧、未观测到车辆的秒以及像素落在标定点凸包外时没有位置输出。
- 相机、会话、时钟、分辨率、时间顺序或坐标不符时抛出 `ValueError`。PROJ 变换本身的失败抛出 `pyproj.exceptions.ProjError`。失败的转换不会占用该车该秒的输出名额。

## 坐标约定

本项目已于 2026-12-09 由用户确认使用 `source_crs="EPSG:2326"`（香港 1980 方格网）和 `target_crs="EPSG:4326"`（WGS84 经纬度）。阶段一传入的 `metric_points` 每行按 `[HK_E, HK_N]` 排列；阶段二输出 `easting_m=HK_E`、`northing_m=HK_N`，以及 `longitude`、`latitude`。模块通过 `always_xy=True` 统一调用顺序，不使用 EPSG:2326 定义中的原生北距、东距顺序。

`easting_m`、`northing_m` 分别是标定文件 `source_crs` 下以米计的东向、北向坐标。源 CRS 必须是同时具有这两个轴的二维投影 CRS。若现场只给出无地理配准的局部平面 XY，需要先确定其投影、原点、方向及与大地基准的关系，再为标定整理可地理转换的投影坐标。

`longitude`、`latitude` 始终按经度、纬度分别以度输出。目标 CRS 必须是二维经纬度 CRS，并显式提供。转换启用 `always_xy=True` 和 `errcheck=True`，禁用 PROJ 的 ballpark 回退，并在最佳变换所需资源不可用时失败。转换精度取决于测绘控制点、CRS、可用的基准转换、标定残差和现场车辆取点误差。 [pyproj Transformer 文档](https://pyproj4.github.io/pyproj/stable/api/transformer.html)

入参和出参由调用方持有。部署前使用独立实测点核对 `(E, N)` 和 `(longitude, latitude)`，再用带时间戳的样例视频核对逐秒输出及断流重置行为。
