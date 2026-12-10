# huawei-infer — 独立部署与逐路 20 FPS 验收

目标为每路每秒至少 20 张不同视频帧完成真实检测；它不是浏览器预览帧率。
2026-12-09 已按用户授权执行共享采集的生产切换试验及回滚：共享链路运行数分钟后多路停帧，验收失败。当前生产恢复原镜像和直连输入，infer worker 与分发服务停止。不得把候选配置或单元测试通过视为部署完成。证据见 logs/shared-capture-plan-20261209-085844/REPORT.md。该结论描述当次切换窗口；后续运行镜像可能已变化，代码同步不代表重新部署，当前状态必须读回确认。

## 1. 已有链路与保留的参数

原始 RTSP → nvurisrcbin/NVDEC → NVMM/nvvideoconvert → nvstreammux → nvinfer/TensorRT FP16 → NvDCF → 元数据计数/SQLite/API。
仅在有人观看时以最高约 10 Hz 复制画面，JPEG 在每路独立线程中处理；预览队列为 latest-only、容量 1。

| 环节 | 当前实现 | 部署时的核对方式 |
| --- | --- | --- |
| 源接入 | RTSP/TCP；200 ms；drop-on-latency=true | 沿用已知起点，不把该值当作任意源的最佳配置；源实际到达须至少 20 FPS |
| 硬解/预处理 | NVDEC、NVMM；预览所需 RGBA/unified memory | caps/运行日志确认实际硬解；不以 GPU 利用率或插件存在代替证据 |
| 组批 | batch=min(10,路数)，40,000 μs 有限等待 | 未满批可超时发出；不要求摄像头数量等于 batch，核对逐路公平性 |
| 检测 | best_b10.engine，FP16，显式 interval=0 | 维持 engine profile 与 batch 兼容；不通过跳检测来伪装 20 FPS |
| 跟踪/计数 | NvDCF、PTS SourceClock/generation、原有 ROI/finish 几何 | 保留源顺序、断流代次、类别投票和事件持久化语义 |
| 预览 | 按需约 10 FPS，队列 1，独立 JPEG 线程 | 页面看见 10 FPS 不等于检测只有 10 FPS；需要 20 FPS 展示时另验编码和客户端 |

本次不改推理主链、engine、跟踪/计数规则或 RTSP 缓冲策略，也没有新增“解码后队列=2”或每源解码 probe。
数据库写入仍在原业务路径；不能描述为全异步。若实测这里成为瓶颈，再单独改造并验证事件不丢失。

## 2. 输入隔离先于启动

当前 .infer_preview/config/sources.txt 与 config/sources.txt 均有 14 路，且与 huawei 生产源完全相同。
现有源不能为了试验而直接再开 14 个摄像头/NVR 连接，也不能改用生产带框 MJPEG 或检测/计数 API。

使用已有、已确认安全接入的原始 RTSP 分发服务时，本项目从它的原始视频出口读取，自己解码和推理。
仅多加一个独立 relay 去拉相同摄像头仍然新增上游连接，不能视为已解决隔离。
若需要把生产改接到共享采集/分发服务，这属于单独的生产变更，须先准备具体方案；本流程不自动执行。
分发实现需隔离消费者缓冲，测试端慢时不能反向阻塞生产；压缩码流不能随意丢参考帧/包。
同机 CPU、内存、磁盘、网络仍然共享，配置检查不能保证物理层面绝对零影响。

安全输入准备完成后，更新本仓库 config/sources.txt。原源清单保留在 .infer_preview/ 下用于核对，不自动覆盖。
camera_key 原本由源 URL 与 crop 计算；共享候选通过 --source-map 将物理 relay URL 一一映射到原始逻辑 URL。拉流使用物理 URL，摄像头 ID、名称、标定和事件关联使用原逻辑身份，因此继续使用各自原库与原标定。映射必须精确覆盖全部输入且身份唯一，拒绝重复 JSON 键，不按相机名模糊匹配。
设备配置入口为 config/shared-sources.txt、config/shared-source-identities.json；真实凭据文件不提交 Git。标定仍为 config/calibration_base.json、config/calibration_overrides.json 与 runtime/camera_regions.json；事件仍写 data/events.sqlite3。修改配置后须重新预检并重建容器以加载，容器内 API 修改的标定持久化于仓库 runtime/。

## 3. 固定本项目资源与运行资产

| 项目 | 本项目 | 生产边界 |
| --- | --- | --- |
| Compose 项目 | huawei-infer | 常规部署不操作生产；本次已授权切换/回滚例外见第 8 节 |
| 宿主 GPU | 2（容器内通常为 0） | GPU 3 属于当前生产；GPU 2 也有其他任务，仍须实测容量 |
| HTTP/预览端口 | 默认 18196/18197/18198 | 不使用 18090/18096/18097/18098 |
| 模型/配置 | 本仓库 models/、config/，只读挂载 | 不动态挂载生产配置、模型或推理结果 |
| 持久化 | 本仓库 runtime/、data/，UID 10001 可写 | 不挂载或覆盖生产数据库、运行时标定 |

.env 复用本项目已有 COUNTING_SINCE；独立库即使基线相同，也不会拥有生产历史事件。
数据目录解析后的真实路径必须在仓库内，不能用软链接绕到生产目录。
models/manifest.json 必须包含当前 engine 和 classes，逐个校验已列出的文件；best.pt 用于重建 engine。
校验通过后也不能假定 engine 适配任意 GPU/SDK，当前仍以 L20 + DeepStream 9/TensorRT 10 的既有环境为准。

## 4. 预检、构建、复核、启动

以下命令从本仓库根执行，先确认当前 Git 修改与目标服务身份：

```sh
cd /home/pzq/huawei-infer
git status --short --branch
python3 scripts/check_deployment.py
sh scripts/deploy.sh
```

check_deployment.py 仅查询 Docker 配置、读本地文件并短暂绑定待发布端口作占用检查，不连接摄像头。
它拒绝生产源主机、HTTP 预览输入、GPU/端口冲突、仓库外挂载、测试可写目录与生产挂载目录重叠、缺失 ROI/finish/方向和模型哈希错误。
为避免“先检查一个参数，实际运行用另一个参数”，受检命令行参数仅接受唯一的完整规范写法。
这是针对本共享服务器的部署检查，需要可读取的 huawei-production-worker-1 元数据及其源列表；这些只作安全比较，不作为 worker 运行输入。
该工具不能识别所有 DNS/IP 别名、验证 relay 上游来源或测量摄像头/网络容量；“PASS”仅表示已列出的静态条件通过。
当前预期结果是拒绝启动，并标明 1–14 行与生产同源；不要通过直接 docker compose up/start/restart 绕过。

deploy.sh 顺序执行：预检 → 只构建 worker → 再次预检 → 只启动本项目 worker 并等待健康。
二次检查防止构建期间现场改变；端口检查与启动之间仍存在竞争，启动失败必须核对实际错误。
修改源码/primary.txt 必须重新构建；单纯 restart 不会更新镜像内容。
已有测试实例需要更新时，先只停止本项目 worker，保留库和标定，再执行该流程。

## 5. 启动后逐路验收

先预热，再连续 30 分钟按 10 秒窗口检查，之后进行 24 小时浸泡；这里是待执行流程，不是本次已完成的结果。

```sh
docker compose ps
curl -fsS http://127.0.0.1:18196/health
docker compose logs --since 30m worker
nvidia-smi
docker stats --no-stream
```

将实际输出保存在根 logs/ 的独立任务目录，记录镜像 ID、输入/模型/配置哈希、容器 StartedAt、RestartCount 和共享负载。
不要保存未经脱敏的 docker inspect 全量输出、源 URL 或凭据；备份与原始证据限制访问。

| 检查对象 | 预期结果 | 异常时停止条件与下一步 |
| --- | --- | --- |
| 每路 status、last_frame_age_s | 每路 active 且持续收到新帧 | 任一路 waiting/stale/标定错误都单列失败；不能只看 healthy=true |
| 每路 fps 与 frames 差分 | 稳态每 10 秒至少 200 张新的检测帧 | 记录低于目标的源与时间窗口；不删掉坏路来美化全路平均 |
| tensor 与业务帧计数 | interval=0，逐帧出现本次 tensor，包括空检测 | 跟踪预测、重复视频帧、缓存结果不能计作新检测；缺元数据停止验收 |
| StartedAt、uptime、source_clock_resets | 同一运行周期内比较 | 重启/PTS 代次改变则分段，禁止跨周期做计数差分 |
| 源帧间隔、解码、处理年龄 | 无持续积压，源本身足够帧率 | 源不足 20 FPS 先处理源端；缺少逐阶段证据不能归因为模型慢 |
| 吞吐与业务质量 | ROI/finish 对齐、事件不丢失、计数符合真值 | 不用丢业务事件来换 FPS；性能与计数正确性分别验收 |
| 生产观测 | 启动前后版本/重启/逐路状态无异常变化 | 发现异常先停止测试 worker，保留证据；不自动重启或回滚生产 |

当前 /health 的 fps 是通过 tensor 检查并完成业务处理的帧速率，tensor_frames 是汇总计数。
它没有完整提供逐源 source_fps/decode_fps、独立新 PTS 推理计数、P95/P99 gap 和 processing_age。
因此它只能作为第一阶段观测，不能单凭该接口证明所有输入都满足“不同新帧、长期 20 FPS”的完整定义。
需要严格性能承诺时，先补这些观测，再进行隔离环境容量与真值验收；本次没有伪造这些指标。
现有 scripts/compare_deepstream.py 是旧计数对比工具，包含旧端口和生产 API 读取，不用于本独立推理性能验收。

## 6. 停止与恢复

```sh
docker compose stop worker
```

只停止本项目，不终止 GPU 2 的其他任务；停止失败要记录退出状态，不把强制终止称为优雅退出。
在线 SQLite 备份使用 backup API；恢复代码/镜像与恢复数据分别处理，不用旧库覆盖新事件。
配置或镜像回退后仍走预检，输入未隔离时保持停止；不自动恢复旧同源 worker。

## 7. 依据与适用范围

参考用户提供的《多路摄像头模型推理技术链路_20fps.md》（2026-12-03 现场快照，2026-12-04 完成）。
该原件是设计依据，不是本项目运行依赖；原文件 SHA256：1cd431f914c07c056ec985f8f9d06279403dd5c27d223ade8b3c09fca761b164。
生产实际运行镜像与宿主工作树存在版本差异；本次分别基于两侧原运行镜像制作最小候选，保留各自链路，不把参考文档的其他项目参数直接覆盖到这里。

- [nvinfer 参数](https://docs.nvidia.com/deepstream/text/DS_plugin_gst-nvinfer)：interval 控制跳过推理批次。
- [nvstreammux 参数](https://docs.nvidia.com/deepstream/text/DS_plugin_gst-nvstreammux)：批量与组批等待。
- [Docker GPU 配置](https://docs.docker.com/compose/how-tos/gpu-support/)：device_ids 指宿主 GPU，不能与容器内序号混用。
- [GStreamer 分支](https://gstreamer.freedesktop.org/documentation/coreelements/tee.html)及[队列](https://gstreamer.freedesktop.org/documentation/coreelements/queue.html)：慢分支隔离与阻塞语义。

官方网页可能指向较新 SDK；新属性须以部署容器 gst-inspect 及实际版本为准，本次未引入新 SDK 专属属性。

## 8. 共享原始流候选、切换与恢复

目标链路：原始 RTSP → MediaMTX 每路单一上游 → 生产 GPU 3 / infer GPU 2，各自解码、运行模型、计数及写自己的数据库。infer 不读取生产检测结果。共享宿主资源和故障源重试仍需实测，不能承诺绝对零影响。

分发部署文件为 compose.raw-relay.yaml，私有配置为 config/raw-relay.json；RTSP 仅在 huawei-infer-raw Docker 网络内，管理 API 只发布至 127.0.0.1:19997。sourceOnDemand=true，未有需求时不取流。API online 表示路径存在，实际可用状态须看 available/ready。

当前候选 compose.raw-worker.yaml 已使用 shared-sources.txt、shared-source-identities.json、固定 r3 镜像和原 data/events.sqlite3；旧 raw-relay-calibration/新库候选已废弃。生产候选位于生产仓库 docker/compose.shared-capture.json。生产和 infer 镜像分别从各自原运行镜像制作，保留其版本差异；未从有未提交改动的生产工作树重新构建。新增 Python 文件在镜像中必须可由 UID 10001 读取，实际用户的 --help 与读取/编译检查已通过。

预检与启动须使用同一 Compose 合并结果；当前停机状态下预检应拒绝，不能绕过后直接启动：

```sh
python3 scripts/check_deployment.py --raw-relay
# 仅在上游故障已查明、生产切换及逐路/鉴权查询恢复验收通过后使用：
docker compose -f compose.yaml -f compose.raw-worker.yaml up -d --no-build --no-deps --wait worker
```

预检核对实际 relay API 配置、规范 URL、模型/标定、GPU 2、持久化与空闲端口。在线同源路径必须有来自健康生产容器真实 IP 的 RTSP read session，且 session/path/reader ID 相符。离线路径只在 available 明确为 false、至少一路在线 reader 已证实时，额外核对固定生产 image/entrypoint/user/完整命令、启动前安装的源与映射哈希及时间、只读挂载和容器内读回；离线项单列，不能计为可用或 FPS 达标。未知状态拒绝。启动前仍须复核生产运行代次和无原始源直连 TCP。

生产切换前必须备份原镜像/启动配置、标定，并用 SQLite backup API 备份两侧数据库。先停旧直连，再启动经 relay 的生产；恢复健康、摄像头身份、实际新帧和鉴权 cameras/counts/events 查询后，才能预检并启动 infer。禁止直接 docker compose build 改写生产候选基础镜像。

失败时先停 infer，再停共享生产，确认停止 relay 上游连接，最后恢复原生产镜像和输入并重载 gateway DNS。恢复代码与数据分开：不将旧 SQLite 备份覆盖回运行库，保留新增事件。此次实际恢复脚本和受限备份位于 logs/shared-capture-plan-20261209-085844/rollback.py 与 rollback/；当前已经恢复原生产，无需再次执行。后续版本变化须重新准备快照及核对脚本前置条件。

本次运行失败：候选最初因 COPY 保留 0600 文件权限而无法启动，已回滚并修正为 0644；r3 初始恢复 10–11 路新帧和三个鉴权查询，数分钟后 relay 报上游 EOF、connection refused/reset，生产多路停帧，故再次回滚。直接原因已观测，上游断连根因尚未定位；未启动 infer，未做 20 FPS 压测或长稳验收。下一步需要对应时间的上游 RTSP 网关日志和会话/保活行为证据，先定位再重试，不在生产上盲目循环切换。

参考：[MediaMTX 按需源配置](https://mediamtx.org/docs/references/configuration-file)、[Control API](https://mediamtx.org/docs/features/control-api)。
