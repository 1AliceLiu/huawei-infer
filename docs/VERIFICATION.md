# 容器验证记录

验证日期：2026-12-08 11:24–11:28 (+08:00)。验证对象：`/home/pzq/huawei-infer` 工作区构建出的独立镜像。源仓库和生产容器只读使用。

## 1. 构建

```sh
cd /home/pzq/huawei-infer
docker build -t huawei-infer:verify-202612081124 .
```

| 项目 | 结果 |
| --- | --- |
| 退出码 | 0 |
| 镜像 | `huawei-infer:verify-202612081124` |
| 镜像 ID | `sha256:98cc806fe8d0b84c60b49b637ac48a2add78410ce4970ff91f5c4d84e727496d` |
| 基础镜像 | `nvcr.io/nvidia/deepstream@sha256:2e45070a…a69a`（本地已有） |
| 构建上下文 | 仅 11 个 Python 模块、`web/`、`deploy/deepstream/`、`Dockerfile`；不含 config/models/data/证书 |
| 日志 | `verification/docker_build.log` |

构建期生成 `/app/deploy/deepstream/libyolo_parser.so` 与 `tracker.yml`。镜像内 11 个 Python 文件与工作区逐文件 SHA256 一致；`grep -rn "/home/pzq/projects/huawei" /app` 无输出；`/app/models` 不存在（运行时由只读挂载提供），符合预期。

## 2. 单元测试

```sh
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/src:ro" -w /src \
  --entrypoint python3 huawei-infer:verify-202612081124 \
  -m unittest discover -s tests -p 'test_*.py' -v
```

| 项目 | 结果 |
| --- | --- |
| 退出码 | 0 |
| 用例 | 98 个，全部通过 |
| 耗时 | 27.104 s |
| 日志 | `verification/unit_tests.log` |

覆盖 `deepstream_adapter`、`deepstream_weak`、`realtime_web` 标定、`record_traffic`、`region_calibration`、`traffic_api`、`traffic_count`、`traffic_push`。

## 3. 临时容器验证

隔离方式：独立 Compose 项目 `huawei-infer-verify`、端口 `18196/18197/18198`、2 路 RTSP（`3151` = 13214，`3149` = 13162）、独立 `verification/config|runtime|data`。GPU 使用 `GPU_ID=3`，与生产共享。未启动 gateway。

```sh
HUAWEI_IMAGE=huawei-infer:verify-202612081124 GPU_ID=3 \
PREVIEW_PORT=18196 PREVIEW_GROUP1_PORT=18197 PREVIEW_GROUP2_PORT=18198 \
RUNTIME_DIR=$PWD/verification/runtime DATA_DIR=$PWD/verification/data \
COUNTING_SINCE=2026-12-08T00:00:00+00:00 \
docker compose -p huawei-infer-verify -f compose.yaml -f verification/compose.override.yaml up -d --wait
```

首次启动失败：容器用户 `10001` 无法写入 root 所有的 `verification/data`，日志为 `sqlite3.OperationalError: unable to open database file`。将验证目录改为 `10001:10001`、权限 `750` 后重试；第二次退出码 0，容器 11 s 内 healthy，未再重启。部署时 `runtime/`、`data/` 必须对容器 UID 10001 可写。

### 3.1 断言结果

| # | 断言 | 结果 | 证据 |
| --- | --- | --- | --- |
| 1 | `/health` 摄像头数等于 2，60 s 内不处于 `waiting_for_frame` | 通过：首查 10 s 时 246 帧、两路 `active`；结束时 85.99 s、2294 帧、0 非有限值、0 source error | `verify_health.json`、`verify_health_final.json` |
| 2 | `/api/traffic/cameras` 返回 200 且 JSON 可解析 | 通过：HTTP 200，2 路摄像头 | `verify_cameras.json` |
| 3 | MJPEG 20 s 内 ≥10 个 JPEG 帧 | 通过：`/stream/0` 20 s 收到 63 个 `FF D8`，11,026,432 字节 | 本次命令输出 |
| 4 | 容器日志无 `Traceback`/`ModuleNotFoundError`/应用文件缺失 | 通过：`[fatal]` 0、`Traceback` 0；仅有基础镜像自带的 GStreamer 可选插件告警（含 `No such file or directory`，与生产镜像相同，不影响 pipeline） | `verify_container.log` |
| 5 | 事件库创建且表可读 | 通过：`events`、`vehicle_counts`、`counts_push_state`、`sqlite_sequence`；事件持续写入（`[timing] db=… events`，最终计数 API 3151=3、3149=36） | `verify_container.log`、`verify_health_final.json` |
| 6 | 镜像内 parser/tracker 存在，模型挂载可读 | 通过：`libyolo_parser.so`、`primary.txt`、`tracker.yml`；`tracker.yml` 为 `checkClassMatch: 0`；`/app/models` 由只读挂载提供 | 第 1 节命令 |
| 7 | 镜像无源仓库绝对路径 | 通过：`grep` 无输出 | 第 1 节命令 |
| 8 | 生产未受影响 | 通过：生产容器 `StartedAt` 始终为 `2026-12-08T03:15:30Z`、healthy；验证容器只挂载 `verification/*`；生产库仅由生产进程写入（事件 811,578 → 811,981），验证库独立 | `prod_before.txt`、`docker inspect` |

### 3.2 运行观察

- 结束时两路均为 `active`：3151 为 7.91 FPS、378 帧、1622 检测；3149 为 27.46 FPS、1916 帧、8919 检测。
- `/snapshot/<i>` 在没有任何 `/stream` 观看者时返回 503，这是现有惰性预览设计（只有存在观看者才拷贝/编码预览帧）；打开流后快照返回 200、1920×1080 JPEG。生产行为相同，本次未改动。
- 验证容器使用全新空库，`COUNTING_SINCE` 为测试值；生产计数基线未被触碰。

## 4. 清理

```sh
docker compose -p huawei-infer-verify down -v --remove-orphans
rm -f verification/data/* verification/runtime/*
```

| 项目 | 结果 |
| --- | --- |
| down 退出码 | 0 |
| 残留容器/网络/卷 | 无（`docker ps -a`、`docker network ls`、`docker volume ls` 均无 `huawei-infer-verify`） |
| 证据 | `verification/verify_up.log`、`verify_down.log`、`verify_container.log`、`verify_health*.json`、`unit_tests.log`、`docker_build.log` |

验证镜像已另打标签 `huawei-infer:range-20261203`（与验证镜像同一 ID），与 `.env` 的默认镜像名一致；该标签仅存在于本机。

## 5. 未验证项

- 14 路摄像头全量并发、长时间稳定性与计数准确性：本次按计划只接 2 路，运行约 86 s。
- nginx gateway、TLS、Bearer 鉴权：不在本仓库范围，由外部网关负责。
- 更换 GPU/TensorRT 后重新导出 engine：本次复用已验证的 L20 engine。
- 冷构建（无 Docker 层缓存）耗时与网络依赖：本次基础镜像和依赖层命中本机缓存。
