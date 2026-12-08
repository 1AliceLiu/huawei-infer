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

**`COUNTING_SINCE` 必须沿用当前生产值**（当前为 `2026-12-03T02:19:21+00:00`）。重置它会改变累计计数基线。端口、GPU 和绑定地址按目标机器调整。

`runtime/` 和 `data/` 必须对容器 UID `10001` 可写：

```sh
chown -R 10001:10001 runtime data
chmod 750 runtime data
```

## 4. 构建

```sh
cd /home/pzq/huawei-infer
docker compose config --quiet
docker compose build worker
```

镜像内已烘焙 Python 源码；修改源码后必须重新 `build`，`restart` 不会加载新代码。

## 5. 启动与验证

```sh
docker compose up -d --wait
docker compose ps
```

验证：

```sh
curl -fsS http://127.0.0.1:${PREVIEW_PORT:-18196}/health
curl -fsS http://127.0.0.1:${PREVIEW_PORT:-18196}/api/traffic/cameras | head -c 500
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:${PREVIEW_PORT:-18196}/stream/0
```

`/health` 的 `healthy` 为 `true`，各摄像头 `status` 不长期停留在 `waiting_for_frame`。预览主页为 `http://<host>:<PREVIEW_PORT>/`。

API（worker 本身不做鉴权，生产必须经外部网关）：

```text
GET /api/traffic/cameras
GET /api/traffic/counts[?camera_id=…&start=…&end=…]
GET /api/traffic/events[?after=…&limit=1..1000]
GET /health
GET /, /stream/<i>, /snapshot/<i>, /calibrate/<i>, /class-roi/<i>
```

## 6. 替换现有生产 worker

1. 备份生产库和运行时标定：
   ```sh
   sqlite3 /path/to/events.sqlite3 ".backup /safe/path/events_backup.sqlite3"
   cp /path/to/camera_regions.json /safe/path/camera_regions.json
   ```
2. 停止旧 worker，释放 GPU 和 `18096–18098` 端口。不要删除旧 `data/`、`runtime/`、`private/`。
3. 让新仓库使用同一份 `COUNTING_SINCE`；数据库可继续使用旧 `data/`（SQLite 备份后切换），或恢复到新仓库 `data/`。
4. 设置 `.env`：`PREVIEW_PORT=18096`、`PREVIEW_GROUP1_PORT=18097`、`PREVIEW_GROUP2_PORT=18098`，然后：
   ```sh
   docker compose up -d --wait
   ```
5. **网关切换**：现有 nginx 的上游是旧 Compose 网络内的 `worker:8000`。新 worker 属于 `huawei-infer` 项目，必须把网关上游改到新 worker（加入同一网络并使用服务名，或代理到主机 `18096`），再做 401 和原 token 验证。此步骤不在本仓库内，切换前必须确认。
6. 验证摄像头顺序/ID、历史事件、累计计数基线、三路预览和客户 API。

只做并排验证时，保持默认端口 `18196–18198`，并使用独立的 `RUNTIME_DIR`/`DATA_DIR`/空库，避免与生产冲突。

## 7. 运维

```sh
docker compose logs -f --tail 200 worker
docker compose restart worker          # 只重启，不更新代码
docker compose down                    # 停止，保留 data/runtime
```

- 数据库在线备份使用 SQLite backup API，不要只复制正在写入的主文件。
- 升级：备份 → `docker compose build worker` → `docker compose up -d --wait`。
- 回滚：继续使用当前 `data/`、`runtime/`，切回上一个已验证镜像标签；不要用旧库覆盖新事件。
- 计数推送当前未启用；`/counts` 不会自动 POST 给客户。需要推送时单独启用 `traffic_push.py`。
- 预览分组：0–6 路在 `PREVIEW_PORT+1`，7–13 路在 `PREVIEW_PORT+2`。远程查看时对三个端口做 SSH 转发，或调整 `PREVIEW_BIND`。

## 8. 上线前检查清单

- [ ] `.env` 的 `COUNTING_SINCE` 与当前生产一致。
- [ ] `config/sources.txt` 路数与顺序正确；`camera_regions.json` 已从旧部署恢复（如使用）。
- [ ] `models/*` 哈希与 `manifest.json` 一致；engine 与 GPU/TensorRT 匹配。
- [ ] `runtime/`、`data/` 对 UID 10001 可写。
- [ ] 目标 GPU 空闲显存足够（生产 14 路约占 32 GB）。
- [ ] 端口 `18096–18098` 未被占用，或已按 `.env` 调整。
- [ ] `docker compose config --quiet` 通过。
- [ ] 启动后 `/health` 健康、摄像头出帧、预览有画面、事件库可写。
- [ ] 外部网关已完成上游切换与鉴权验证，8000 不直接暴露公网。

验证证据和已知限制见 `docs/VERIFICATION.md`；文件来源与哈希差异见 `docs/INVENTORY.md`、`docs/BASELINE.md`。
