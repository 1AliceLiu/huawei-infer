# 文件清单

目标仓库只保留 DeepStream worker 推理链路。`是` 表示进入 Git，`否` 表示仅本地运行资产、由 `.gitignore` 排除。

## 1. 运行代码

| 源路径 | 目标路径 | 入 Git | 依赖/理由 |
| --- | --- | --- | --- |
| `deepstream_worker.py` | `deepstream_worker.py` | 是 | worker 入口、DeepStream pipeline、HTTP 健康检查与预览 |
| `deepstream_adapter.py` | `deepstream_adapter.py` | 是 | NvDCF 原生 ID 适配、PTS 源时钟 |
| `deepstream_weak.py` | `deepstream_weak.py` | 是 | 遮挡保持、弱检测续跟、预测过线 |
| `realtime_web.py` | `realtime_web.py` | 是 | MJPEG、标定页面、HTTP 服务；被 worker 导入 |
| `region_calibration.py` | `region_calibration.py` | 是 | 标定校验/存储、camera key |
| `traffic_api.py` | `traffic_api.py` | 是 | 跟踪状态、事件存储、API |
| `traffic_count.py` | `traffic_count.py` | 是 | 单线/多线计数、类别投票 |
| `traffic_push.py` | `traffic_push.py` | 是 | 计数推送；realtime_web 导入，worker 未启用推送 |
| `record_traffic.py` | `record_traffic.py` | 是 | 计数时序校验；traffic_count 导入 |
| `stage_timing.py` | `stage_timing.py` | 是 | 阶段耗时统计 |
| `video_recorder.py` | `video_recorder.py` | 是 | 视频录制；realtime_web 导入 |

本地 import 闭包：`deepstream_worker → deepstream_adapter/deepstream_weak/realtime_web/region_calibration/stage_timing/traffic_api`；`realtime_web → traffic_api/traffic_push/video_recorder/region_calibration/stage_timing`；`traffic_api → traffic_count/region_calibration`；`traffic_count → record_traffic/region_calibration`。11 个模块全部保留。

## 2. 前端与检测资源

| 源路径 | 目标路径 | 入 Git | 说明 |
| --- | --- | --- | --- |
| `web/calibration.html` | `web/calibration.html` | 是 | 计数标定页 |
| `web/calibration.js` | `web/calibration.js` | 是 | 标定交互 |
| `web/class_roi.html` | `web/class_roi.html` | 是 | 分类 ROI 页 |
| `web/class_roi.js` | `web/class_roi.js` | 是 | 分类 ROI 交互 |
| `docker/primary.txt` | `deploy/deepstream/primary.txt` | 是 | nvinfer 配置，镜像内 `/app/deploy/deepstream/primary.txt` |
| `docker/yolo_parser.cpp` | `deploy/deepstream/yolo_parser.cpp` | 是 | 构建期编译为 `libyolo_parser.so` |

镜像构建期还会生成 `/app/deploy/deepstream/libyolo_parser.so` 和 `tracker.yml`（`checkClassMatch: 0`），源代码不复制这两个生成物。

## 3. 测试

| 源路径 | 目标路径 | 入 Git | 说明 |
| --- | --- | --- | --- |
| `tests/test_deepstream_adapter.py` | 同名 | 是 | 适配器与源时钟 |
| `tests/test_deepstream_weak.py` | 同名 | 是 | 弱续跟与预测过线 |
| `tests/test_realtime_calibration.py` | 同名 | 是 | 标定页面/HTTP |
| `tests/test_record_traffic.py` | 同名 | 是 | 计数时序 |
| `tests/test_region_calibration.py` | 同名 | 是 | 标定存储 |
| `tests/test_traffic_api.py` | 同名 | 是 | 事件库与 API |
| `tests/test_traffic_count.py` | 同名 | 是 | 过线计数、类别投票 |
| `tests/test_traffic_push.py` | 同名 | 是 | 推送重试与接收端 |
| `scripts/compare_deepstream.py` | `scripts/compare_deepstream.py` | 是 | 仅因测试导入而保留的 API 快照/差值工具 |
| `scripts/receive_traffic_counts.py` | `scripts/receive_traffic_counts.py` | 是 | 仅因测试导入而保留的计数接收端 |

`scripts/` 只保留上述 2 个测试依赖，不复制数据集、训练、标注、评估脚本。

## 4. 运行资产（本地，不入 Git）

| 源路径 | 目标路径 | 入 Git | 说明 |
| --- | --- | --- | --- |
| `docker/config/sources.txt` | `config/sources.txt` | 否 | 14 路 RTSP，含内网地址 |
| `docker/config/calibration_base.json` | `config/calibration_base.json` | 否 | 基础标定，只读 |
| `docker/config/calibration_overrides.json` | `config/calibration_overrides.json` | 否 | 覆盖标定，只读 |
| `docker/models/best_b10.engine` | `models/best_b10.engine` | 否 | L20/TensorRT 10 专用，44 MB |
| `docker/models/best.pt` | `models/best.pt` | 否 | 原始权重，44 MB |
| `docker/models/classes.json` | `models/classes.json` | 否 | 12 类映射，运行时必需 |
| `docker/models/manifest.json` | `models/manifest.json` | 是 | 模型哈希/大小，不含敏感信息 |
| `docker/models/README.md` | `models/README.md` | 是 | 模型适用环境说明 |
| `docker/.env` | `.env`（权限 600） | 否 | 端口、GPU、`COUNTING_SINCE`；已改为目标镜像名 |
| — | `runtime/.gitkeep` | 是 | 运行时标定目录占位 |
| — | `data/.gitkeep` | 是 | 事件库目录占位 |

未复制 `docker/runtime/camera_regions.json`（线上标定状态，部署时从旧部署恢复或重建）、`docker/data/events.sqlite3`（生产库）、`docker/private/`（TLS/token，属 gateway）。

## 5. 构建、编排与文档

| 文件 | 说明 |
| --- | --- |
| `Dockerfile` | 基础镜像、依赖、源码 COPY、parser 编译、tracker 配置，与生产 Dockerfile 等价 |
| `compose.yaml` | 仅 worker；GPU、端口、挂载、健康检查；不包含 gateway |
| `.dockerignore` | 构建上下文仅放行代码、`web/`、`deploy/`、`Dockerfile` |
| `.gitignore` | 排除 `.env`、`config/`、`models/*`、`runtime/*`、`data/*`、`verification/` |
| `.env.example` | 本地配置模板与恢复步骤 |
| `README.md` | 构建、启动、恢复、上线检查、网关边界 |
| `docs/INVENTORY.md` | 本文件 |
| `docs/BASELINE.md` | 源/镜像哈希差异、生产基线 |
| `docs/VERIFICATION.md` | 构建、测试、容器验证与清理证据 |

## 6. 明确不复制

`docker/nginx.conf`、`docker/private/`（gateway/TLS/token）、`docker/data/`、`docker/runtime/`、`docker/legacy/`、`deploy/deepstream/` 旧 shadow 部署、`dataset/`、`runs/`、`experiments/`、`auto_check_dataset/`、`output/`、`logs/`、`temp/`、`tasks/`、`train*.py`、其余数据集/训练/审计脚本。
