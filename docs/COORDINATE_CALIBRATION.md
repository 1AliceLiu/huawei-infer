# 固定摄像头的路面坐标标定

在同一幅固定摄像头画面上选取至少六个可辨认的路面点。每个点都需要现场测得的平面坐标，按东向 E、北向 N 排列，单位为米。控制点和检查点应覆盖要上报的车道、近处及远处。适用条件为路面近似共面、相机位置和镜头设置固定。

| 输入 | 约定 |
| --- | --- |
| `pixel_points` | 每行 `[x, y]`，原图左上为原点，向右和向下为正，允许亚像素。范围为 `0 ≤ x < width`、`0 ≤ y < height` |
| `metric_points` | 与像素逐行对应的 `[E, N]`，来自同一个米制平面坐标系 |
| `camera_id`、`frame_size` | 稳定的相机标识和标定画面尺寸 `(width, height)`。运行时尺寸、裁切、缩放、旋转及镜头畸变处理必须与标定一致 |
| `source_crs` | 现场提供的坐标系标识，须同时核实测量资料中的基准、分带和单位。标定阶段保存此标识，地理转换阶段依据 CRS 定义检查单位 |
| `calibration_id` | 标定版本的唯一标识。重新选点或改变视角后使用新的标识 |

点位须在两个方向上分散。两行三列的六个点即使覆盖四角，仍会使二次设计矩阵降秩。原因是所有点都满足 `(y - y₁)(y - y₂) = 0`。可选取不同深度、不同横向位置的点，另留实测点验证。代码同时检查数值、重复点、秩和归一化矩阵的条件数（上限 `10⁸`）。

## 拟合、保存与读取

以下变量由调用方从该摄像头的标定资料填写。将每个模型作为独立版本保存在仓库内受限的项目数据目录。用新文件名保存，保留旧版本用于回退。

```python
import json
from coordinate_trans.calibration import QuadraticCalibration

model = QuadraticCalibration.fit(
    pixel_points, metric_points,
    camera_id=camera_id, frame_size=(width, height),
    source_crs=source_crs, calibration_id=calibration_id,
)
with model_path.open("x", encoding="utf-8") as out:
    json.dump(model.to_dict(), out, ensure_ascii=False, allow_nan=False)
with model_path.open(encoding="utf-8") as src:
    restored = QuadraticCalibration.from_dict(json.load(src))

easting_m, northing_m = restored.transform((x, y))
```

调用方应核对相机、版本和画面几何，再传入与标定图一致的像素位置。`transform` 仅接受画幅内、且落在控制点凸包内（含边界）的点，越界抛出 `ValueError`。凸包只限定插值范围，路面 ROI 可进一步排除绿化带等不适用区域。相机移动、变焦、裁切或图像旋转变化时须重新核对标定，即使宽高相同。

## 模型格式与误差

JSON v1 包含 `version=1`、`unit="m"`、输入表中的相机标识、尺寸、CRS 和版本，以及以下数值字段。

| 字段 | 定义 |
| --- | --- |
| `center`、`scale` | 像素控制点的二维均值和两轴跨度的最大值。令 `[u, v] = ([x, y] - center) / scale` |
| `coefficients` | 6 行 2 列。行依次对应 `[1, u, v, u², v², uv]`，列依次为 E、N。特征行乘以系数矩阵直接得到米制坐标 |
| `pixel_hull` | 控制点凸包的原图像素顶点。顺序从字典序最小的顶点开始，在数值 xy 平面逆时针排列 |

二次项顺序参考配套工具的 `src/lib/transformer.ts`。Python 实现对归一化矩阵直接执行 NumPy 最小二乘，同时拟合 E、N 两列。

六个独立约束能精确插值，即使标错一个点也可能得到接近零的控制点残差。现场验收请使用未参与拟合、位于凸包内的实测检查点，比较每个点的平面距离误差和不同车道、远近区域的误差。以下计算以米为单位，`check_pairs` 至少包含一组 `(pixel, measured_en)`。

```python
from math import dist, sqrt

errors_m = [dist(restored.transform(pixel), measured_en) for pixel, measured_en in check_pairs]
rmse_m = sqrt(sum(error**2 for error in errors_m) / len(errors_m))
max_error_m = max(errors_m)
```

验收阈值按现场业务需求约定。合成数据测试覆盖公式、JSON 往返及退化输入。实际精度取决于标定点测量、控制点分布、道路形态和车辆像素点的选择。
