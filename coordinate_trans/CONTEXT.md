# 坐标转换 — 标定与逐秒车辆坐标

独立 Python 模块；输入上游提供的原画面像素观测，输出米制位置及经纬度。当前没有接入 DeepStream worker 或生产数据库。

## Inputs

- Working（本次）：`calibration.py`、`runtime.py`、`__init__.py`
- Reference（稳定参考）：`requirements.txt`
- Reference（接口与边界）：`../docs/COORDINATE_CALIBRATION.md`
- Reference（运行约定）：`../docs/COORDINATE_RUNTIME.md`
- Reference（现场数据待办）：`../docs/COORDINATE_STATUS.md`
- Reference（维护规则）：`../_shared/agent-rules.md`

## Process

1. 修改映射模型或逐秒输出前，搜索调用方并核对两份坐标测试。
2. 使用调用方提供的像素点、画面尺寸、摄像头身份、跟踪会话和显式时钟。
3. 安装本模块已有 requirements.txt；宿主环境与推理容器分别验证。

## Outputs

QuadraticCalibration 标定模型及 VehiclePositionRuntime 的逐秒结果；实际标定与业务输出保留在各环境自己的配置和数据目录。验证证据写根 logs/。

## Check

从仓库根运行 `python -m unittest discover -s tests -p 'test_coordinate_*.py' -v`，核对实际通过数量及环境版本。

## 边界

源 CRS 为已确认的 EPSG:2326，目标为 EPSG:4326；仍需现场控制点验收。数学回归通过不代表现场标定精度或生产接入完成。
