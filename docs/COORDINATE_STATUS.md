# 车辆坐标转换任务状态

## 已确认需求与边界

- 用户确认摄像头固定、路面近似平面，指定二次多项式。
- 阶段一：至少六组像素与米制坐标，拟合并保存映射。
- 阶段二：每辆车每秒一个像素观测，输出米制坐标及经纬度。
- 车辆像素位置选择后续单独讨论，本次输入为上游已提供的像素位置。
- 现场六组标定点尚未提供；不得猜测。
- 2026-12-09 用户先补充米制字段为 `HK_E`、`HK_N`，随后明确确认源 CRS 为香港 1980 方格网 `EPSG:2326`，目标经纬度 CRS 为 WGS84 `EPSG:4326`。模块输入顺序为 `(HK_E, HK_N)`，输出字段为 `longitude`、`latitude`。
- 此前样例按已确认 CRS 换算后超出香港适用范围；数值及其来源仍需核实。坐标系已确认不代表该样例已验收，未修改任何实际标定配置。
- 本次为独立 Python 模块开发与本地验证，不接入生产视频、现有计数数据库或对外发送数据。

## 基线与分工

- 开始时 Git 工作区干净，基线 `d96e1af2f7973cec6a51996d74141ffc60a2fde6`。
- 总 agent 负责契约协调、独立复核、组合验证和最终交付。
- `/root/coordinate_calibration`：标定模块、测试与标定文档；模型 `gpt-6.2-astra`，推理强度 high。
- `/root/coordinate_runtime`：运行模块、测试、依赖与运行文档；模型 `gpt-6.2-sol`，推理强度 high。
- 两个子代理均已评估当前模型足够；需要切换时由总 agent 重新分配。
- 子代理独占各自文件，交叉复核只读；公共集成文件由总 agent 管理。

## 约定接口

- 标定入口 `coordinate_trans.calibration.QuadraticCalibration`。
- `.fit(pixel_points, metric_points, *, camera_id, frame_size, source_crs, calibration_id)`。
- `.transform(pixel)` 返回 `(E, N)`，拒绝画面及标定覆盖范围外的点。
- `.to_dict()` / `.from_dict()` 保存并校验模型，不依赖外部标定工具源码。
- 运行侧使用显式时钟类别、车辆身份及跟踪会话，禁止混用时间基准或不同画面尺寸。

## 当前验证状态

2026-12-08 本地模块实现及交叉复核完成；未做生产接入。

| 检查 | 实际结果 | 原始证据 |
| --- | --- | --- |
| 总控组合验证 `python -m unittest discover -s tests -p 'test_coordinate_*.py' -v` | 13 通过，0 失败/错误/跳过，退出 0；隔离环境 Python 3.14.6、NumPy 2.4.6、pyproj 3.7.2 | `logs/coordinate_final_combined_verification.log` |
| 子代理显式版本验证（相同 unittest 命令） | Python 3.12.15、NumPy 2.2.6、pyproj 3.7.2，13 通过，退出 0 | `logs/coordinate_calibration_pinned_verification.log` 最后执行段；前段保留依赖版本断言失败 |
| 原有计数回归 `python -m unittest discover -s tests -p test_traffic_count.py -v` | 22 通过，退出 0 | `logs/coordinate_existing_regression.txt` |
| 两子代理独立交叉复核 | 已修复并复测无跟踪 ID、亚像素边界；独立 UTM 中央经线控制算例通过 | `logs/coordinate_calibration_review.log`、`logs/coordinate_runtime_calibration_review.log` |

标定最终补丁和原始测试见 `logs/coordinate_calibration_final.patch`、`logs/coordinate_calibration_final_verification.log`；运行补丁和测试见 `logs/coordinate_runtime.patch`、`logs/coordinate_runtime_verification.log`。
初版证据保留，开发边界问题与恢复说明汇总于 `debug_sum/coordinate_boundaries.md`。

入口及持久化示例见 [标定文档](COORDINATE_CALIBRATION.md) 和 [运行文档](COORDINATE_RUNTIME.md)。
依赖声明为 `coordinate_trans/requirements.txt`；默认宿主 Python 没有 pyproj，本次运行测试使用隔离环境。

数学样本通过不等于现场精度合格。源/目标 CRS 已确认，待用户提供实际六组控制点，并单独讨论车辆像素取点，之后才可现场标定、接入跟踪及逐秒输出。未运行整个 DeepStream 测试集或 GPU/视频验证。

## 恢复范围

本次不写生产配置或业务数据；撤回时仅撤回本次新增模块及文档，保留后续用户改动。
当前 Docker 构建采用显式白名单，本次模块尚未加入生产镜像。
