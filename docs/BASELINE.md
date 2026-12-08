# 基线记录（2026-12-08）

## 1. 源仓库与目标仓库

| 项目 | 值 |
| --- | --- |
| 源仓库 | `/home/pzq/projects/huawei` |
| 源仓库 HEAD | `28d0bb9`（`feat: add compare_deepstream script ...`） |
| 源仓库工作区 | 有未提交改动，见 3.1；本次按用户要求复制工作区版本 |
| 目标仓库 | `/home/pzq/huawei-infer` |
| 目标仓库初始提交 | `570bb5a`（`Initial commit`） |
| 本次提取时间 | 2026-12-08 11:23–11:28 (+08:00) |

## 2. 生产运行现场（只读）

| 项目 | 值 |
| --- | --- |
| Compose 项目 | `huawei-production` |
| Worker 容器 | `huawei-production-worker-1`，`running / healthy` |
| Worker 镜像 | `huawei-traffic:range-20261203` |
| 镜像 ID | `sha256:b330019fa15c4f670b8ee2d7d27913773994388f720ab3a89375f2b8b8425b3b` |
| 启动时间 | `2026-12-08T03:15:30.597580725Z`（本次全程未变化） |
| GPU | GPU 3，NVIDIA L20，46 GB；提取时已用约 32.6 GB |
| 端口 | `18096→8000`、`127.0.0.1:18097→8001`、`127.0.0.1:18098→8002`、`192.168.1.25:18090→8443` |
| 生产库 | `/home/pzq/projects/huawei/docker/data/events.sqlite3`（466 MB） |
| 生产库基线 | 11:23:03 事件 811,578、SHA256 `135cc6ee…a997`；11:25:49 事件 811,760、SHA256 `246d6bc9…ac12`。运行中持续写入，哈希仅作现场参考。 |
| 运行环境 | DeepStream 9.0、TensorRT 10.14.1、Python 3.12.3、torch 2.9.1+cpu、numpy 2.2.6 |

基线摄像头状态（`GET /health`，只读）：

| 摄像头 | 状态 | fps |
| --- | --- | ---: |
| 14256 | needs_calibration | 23.0 |
| 14258 | needs_calibration | 22.91 |
| dahua1003293 | waiting_for_frame | 0 |
| 14254 | needs_calibration | 23.0 |
| 14253 | needs_calibration | 23.0 |
| 14251 | needs_calibration | 23.73 |
| dahua1003243 | waiting_for_frame | 0 |
| dahua1003241 | active | 0.18 |
| 14245 | needs_calibration | 22.91 |
| 1313 | needs_calibration | 25.0 |
| 3151 | active | 9.27 |
| 3150 | active | 25.09 |
| 3149 | active | 22.91 |
| 2756 | active | 23.0 |

## 3. 源工作区与运行镜像的代码差异

运行镜像内代码是 2026-12-03 版本，工作区有两处预览分组相关改动。两处均不涉及推理、启动参数、鉴权或数据库，因此按任务默认采用工作区版本并在此记录。

| 文件 | 工作区 SHA256 | 镜像内 SHA256 | 差异 |
| --- | --- | --- | --- |
| `deepstream_worker.py` | `72d4e719…c56aa` | `fda0f2f6…f9270` | 增加 `Handler.stream_group_size = 7` |
| `realtime_web.py` | `d0010f63…559b` | `fc37ea8b…ffd1` | `grid_page` 支持 `group_size`；主页增加 `Cache-Control: no-store`；仅绑定通配地址时打印局域网地址 |
| `deepstream_adapter.py` | `cb9360c1…4fe12` | 相同 | — |
| `deepstream_weak.py` | `e872a715…0f70e` | 相同 | — |
| `traffic_api.py` | `cb2993b2…e9ea0` | 相同 | — |
| `traffic_count.py` | `0097eebc…ace07` | 相同 | — |
| `region_calibration.py` | `ff400e48…2cae5` | 相同 | — |
| `stage_timing.py` | `9e214f8e…9fde6` | 相同 | — |
| `traffic_push.py` | `56d3f3ad…f5695` | 相同 | — |

## 4. 运行资产哈希

模型（与源仓库 `docker/models/manifest.json` 一致）：

| 文件 | SHA256 |
| --- | --- |
| `models/best_b10.engine` | `8771d30661e4b5d962515781279b4b8a2e40c3b9a41d6385dc0b1429b6390c30` |
| `models/best.pt` | `b6b843a9be8470424c6191309f2c853f3457c4561ac59991b761107c3e1ed8f2` |
| `models/classes.json` | `8536b45c828656ac0e74cd3f4520fae2c95c876a9697dd0c55e9de5a4cb7ab30` |

配置：

| 文件 | SHA256 |
| --- | --- |
| `config/sources.txt` | `b7ac1a101496e58a53421348b3d67048c4bb65a81bfd0257133993b8b111d6fc` |
| `config/calibration_base.json` | `6a03fa1f5e0d8192b2a6d87423cd054909787cd2ab672caa1fb62762428d0356` |
| `config/calibration_overrides.json` | `b640972e8278e6a5340a89ef774fa4395c4042d51c1b4da9f17bdeb73d61d079` |

## 5. 构建基础

- 基础镜像：`nvcr.io/nvidia/deepstream@sha256:2e45070ad134b9ab2caa4a97ba4d52fa8744a4f0db30900bd92828d51425a69a`
- 依赖版本沿用生产镜像：torch/torchvision 2.9.1/0.24.1（CPU 源）、numpy 2.2.6、ultralytics 8.4.130、lap 0.5.13、av 19.0.1、pyds 1.2.2。
- 模型 engine 绑定 L20 / TensorRT 10，换 GPU 或 TensorRT 版本时必须从 `best.pt` 重新导出并验证。
