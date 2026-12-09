# huawei-infer

香港路侧 RTSP 车辆检测、分类、跟踪和过线计数的**生产推理 worker**。DeepStream 9 + TensorRT + NvDCF，输出 12 类车型的过线事件和累计计数，事件写入 SQLite，并通过 HTTP API、MJPEG 预览和标定页对外提供。

本仓库只包含推理 worker。**不包含 nginx gateway、TLS 证书和 token**；对外 HTTPS 与鉴权必须由现有部署或独立网关提供。

## 1. 推理链路

```text
RTSP (nvurisrcbin/NVDEC/TCP)
  → nvvideoconvert → nvstreammux (1920×1080, batch≤10)
  → nvinfer (best_b10.engine, YOLO, 300×6)
  → nvtracker (NvDCF, checkClassMatch=0)
  → tracker src pad probe
      → WeakContinuation（遮挡保持、弱检测续跟、预测过线）
      → NativeTracker → TrafficCamera
          → 跨类别 NMS / 标定 / ROI / 计数线
          → LineCounter 或 MultiLineCounter → ClassVote
  → EventStore (SQLite WAL)
  → HTTP API + MJPEG
```

生产模块：

| 文件 | 用途 |
| --- | --- |
| `deepstream_worker.py` | worker 入口、DeepStream pipeline、`/health` |
| `deepstream_adapter.py` | NvDCF 原生 ID、PTS 源时钟 |
| `deepstream_weak.py` | 遮挡保持、弱检测续跟、预测过线 |
| `realtime_web.py` | MJPEG、标定页、HTTP 服务 |
| `region_calibration.py` | 标定校验/存储、camera key |
| `traffic_api.py` | 跟踪状态、事件存储、API |
| `traffic_count.py` | 单线/多线计数、类别投票 |
| `traffic_push.py` | 计数推送（worker 当前未启用） |
| `record_traffic.py` | 计数时序校验 |
| `stage_timing.py` | 阶段耗时统计 |
| `video_recorder.py` | 视频录制（worker 当前未启用） |
| `web/` | 计数标定、分类 ROI 前端 |
| `deploy/deepstream/` | nvinfer 配置与 YOLO parser 源码 |
| `config/` | 源列表、基础/覆盖标定（本地，不入 Git） |
| `models/` | engine、权重、类别（本地，不入 Git） |
| `runtime/` | 页面编辑后的标定（可写） |
| `data/` | 事件数据库（可写） |

## 2. 前置条件

- NVIDIA GPU（当前生产为 **L20**）、驱动与 NVIDIA Container Toolkit。
- Docker Compose v2。
- `models/best_b10.engine` 与 GPU/TensorRT 版本匹配。当前 engine 绑定 **L20 + DeepStream 9 + TensorRT 10**；更换 GPU 或 TensorRT 版本必须从 `best.pt` 重新导出并验证。
- 首次构建需要访问 `nvcr.io`、PyPI 和 GitHub Releases。

## 3. 恢复运行资产

Git 只包含代码、构建文件和文档。新机器部署前，从安全备份恢复以下内容，权限保持容器用户 `10001` 可读：

```text
config/
  sources.txt                  RTSP 列表，每行一路
  calibration_base.json        基础标定
  calibration_overrides.json   覆盖标定
models/
  best_b10.engine              TensorRT engine
  best.pt                      原始权重
  classes.json                 类别 id → 名称
  manifest.json                哈希/大小
runtime/                       可为空；页面编辑后的标定写这里
data/                          可为空；首次启动创建 events.sqlite3
```

校验模型：

```sh
python3 - <<'PY'
import hashlib, json
m = json.load(open('models/manifest.json'))
for name, info in m.items():
    digest = hashlib.sha256(open('models/' + name, 'rb').read()).hexdigest()
    print(name, 'OK' if digest == info['sha256'] else 'MISMATCH')
PY
```

`.env` 不入 Git。从 `.env.example` 复制并填入真实值：

```sh
cp .env.example .env
chmod 600 .env
# 编辑 .env：HUAWEI_IMAGE、GPU_ID、端口、COUNTING_SINCE
```

**复用本项目数据时，`COUNTING_SINCE` 必须保持既有值**（当前为 `2026-12-03T02:19:21+00:00`）。重置它会改变累计计数基线。端口、GPU 和绑定地址按目标机器调整。

`runtime/` 和 `data/` 必须对容器 UID `10001` 可写：

```sh
chown -R 10001:10001 runtime data
chmod 750 runtime data
```

## 4. 独立测试部署

先按[部署与逐路 20 FPS 验收流程](docs/DEPLOYMENT.md)准备原始流输入、标定和隔离资源。
目标是每路真实检测至少 20 FPS；现有按需 MJPEG 预览约 10 FPS，两者分别验收。

```sh
cd /home/pzq/huawei-infer
python3 scripts/check_deployment.py
sh scripts/deploy.sh
```

部署脚本先检查，再构建镜像，构建后重新检查才启动本项目 worker。
预检查询 Compose 与生产容器的配置，不发起摄像头连接，不读取生产检测或计数结果。
当前 14 路源与生产同源，检查会拒绝启动；须先落实隔离的原始流分发。
GPU 固定为宿主 GPU 2，独立端口默认 18196–18198；GPU 3 与 18090/18096–18098 留给生产。
重建前若测试 worker 已在运行，先只停止本项目 worker，再走上述部署流程。

## 5. 启动后的检查

仅在预检通过且已部署后执行，默认测试地址如下；端口调整时同步修改命令：

```sh
docker compose ps
curl -fsS http://127.0.0.1:18196/health
docker compose logs --since 5m worker
```

必须逐路检查 status、fps、frames、last_frame_age_s 和 source_clock_resets。
当前 healthy 只要求至少一路近期有帧，不能证明全部源正常，也不能替代 20 FPS 验收。
不要使用长连接 /stream 做不设时限的命令行健康检查。

API：

```text
GET /api/traffic/cameras
GET /api/traffic/counts[?camera_id=…&start=…&end=…]
GET /api/traffic/events[?after=…&limit=1..1000]
GET /health
GET /, /stream/<i>, /snapshot/<i>, /calibrate/<i>, /class-roi/<i>
```

worker 本身不做鉴权；对外访问须使用已有受保护入口或 SSH 转发。

## 6. 与 huawei 生产的边界

本流程只部署 huawei-infer，不停止或替换 huawei-production worker/gateway，不切换生产网关。
模型、配置、runtime、data 均使用本仓库真实目录，不挂载生产数据库或动态读取生产标定。
生产 /stream、/snapshot、检测/计数 API 不作为本项目的推理输入。
旧 .infer_preview/run_preview.sh 是生产画面转发入口，不用于独立推理部署。

原始流分发是单独的接入工程。若要让生产改从共享分发服务读取，涉及生产链路变更，不能用本测试流程顺带切换。
共享分发不会必然平分帧率，但独立队列、慢消费者处理和共享资源开销都需要实际验证。

## 7. 运维

```sh
docker compose logs -f --tail 200 worker
docker compose stop worker             # 仅停止本项目，保留 data/runtime
docker compose down                    # 停止，保留 data/runtime
```

- 数据库在线备份使用 SQLite backup API，不要只复制正在写入的主文件。
- 升级：备份 → 只停止本项目 worker → `sh scripts/deploy.sh`；不通过直接 restart 绕过预检。
- 回滚：继续使用当前 `data/`、`runtime/`，切回上一个已验证镜像标签；不要用旧库覆盖新事件。
- 计数推送当前未启用；`/counts` 不会自动 POST 给客户。需要推送时单独启用 `traffic_push.py`。
- 预览分组：0–6 路在 `PREVIEW_PORT+1`，7–13 路在 `PREVIEW_PORT+2`。远程查看时对三个端口做 SSH 转发，或调整 `PREVIEW_BIND`。

## 8. 上线前检查清单

- [ ] `.env` 的 `COUNTING_SINCE` 保持本项目已有数据所用的基线；相同基线不会导入生产历史。
- [ ] `config/sources.txt` 路数与顺序正确；`camera_regions.json` 已从旧部署恢复（如使用）。
- [ ] `models/*` 哈希与 `manifest.json` 一致；engine 与 GPU/TensorRT 匹配。
- [ ] `runtime/`、`data/` 对 UID 10001 可写。
- [ ] 目标 GPU 空闲显存足够（生产 14 路约占 32 GB）。
- [ ] 测试端口 `18196–18198` 未被占用；不使用生产 GPU 3 或生产端口。
- [ ] `python3 scripts/check_deployment.py` 通过，且原始流分发的上游接入已确认不会另开生产摄像头连接。
- [ ] 启动后 `/health` 健康、摄像头出帧、预览有画面、事件库可写。
- [ ] 未切换生产网关；测试对外入口的访问控制已验证。
- [ ] 按部署文档保留逐路稳态 FPS 证据；尚未执行的性能测试不得标为达标。

验证证据和已知限制见 `docs/VERIFICATION.md`；文件来源与哈希差异见 `docs/INVENTORY.md`、`docs/BASELINE.md`。

## 9. 坐标转换与两端代码同步

独立坐标模块入口见 [coordinate_trans/CONTEXT.md](coordinate_trans/CONTEXT.md)，接口说明见 [标定](docs/COORDINATE_CALIBRATION.md)、[逐秒输出](docs/COORDINATE_RUNTIME.md)；现场控制点和接入待办见 [任务状态](docs/COORDINATE_STATUS.md)。坐标模块使用已验证的 Python 3.12+ 环境，依赖安装命令为 `python -m pip install -r coordinate_trans/requirements.txt`。远端默认宿主 Python 3.10 未安装该模块依赖，本次完整回归使用独立 Python 3.12 容器。

本地和 ESGAIserver 的整合分支为 `integration/local-remote-20261209`。两侧原 master 保留；同步仅更新项目代码、文档与目录契约，各自的真实配置、模型、数据库和历史日志保留原位。本次代码同步没有部署或重启容器；部署报告只代表所注明的历史窗口，当前状态须重新查询。
