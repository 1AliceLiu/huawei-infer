# 相机原图与车道标注

本阶段在一张固定底图上逐车道绘制多边形 mask，并记录路面标定点的原图像素。每个多边形代表一条车道。

## 准备原始帧

在仓库根目录运行，Python 需要 Pillow。先核对目标相机编号，并确认其画面与实际取点使用的推理画面具有相同的裁切、缩放、旋转和去畸变状态。选择车道路面清晰的单帧 JPEG 或 PNG。工具保留输入的原始图像字节。

现场使用正在运行的 worker。将其已核实的 HTTP 基地址或本地转发地址赋给 `$workerBase`，运行：

```powershell
python calibration_stage1/acquire_3149.py --camera-id 2756 --base-url $workerBase
```

脚本保留旧文件名；省略 `--camera-id` 时仍为 3149。此入口精确定位唯一且有近期帧的目标相机，临时订阅该 worker 的 HTTP 预览，重新核对相机身份，然后从同一相机的 `/calibration-frame/` 接口获取画框叠加前的推理画面。下载结束即关闭订阅。预览数据只用来触发 worker 保留底图。该接口返回 worker 编码的原尺寸 JPEG，画面最近活跃时间来自相机状态，实际曝光时间未知时留空。输出 JSON 中的 `frame` 和 `metadata` 对应该次保存的文件。

本次选用的 3149 底图为 1920 × 1080，位于 `data/3149/capture-01c736f49a274a1289a13e6d1732d648/`。打开此图即可开始描画。若已有适用的原始文件，也可导入：

```powershell
python calibration_stage1/capture.py --camera-id 2756 --file $originalFrame --geometry $verifiedGeometry
```

若现场已有经核实的 HTTP 原始帧端点，可将 `--file $originalFrame` 换为 `--url $originalFrameUrl`。页面缩略图和带叠加层的预览截图只供认图。下载工具只读取显式指定的端点。标准输出的两行分别为保存的底图路径与元数据路径。

若已从上游核实该帧的采集时间，可传入带时区的 `--captured-at`。未知时记录为空，`fetched_at` 记录本工具接收或导入该帧的时间。元数据另存原图尺寸、SHA256、输入来源类型和经核实的几何说明。

## 打开标注页面

把上一步输出的路径分别赋给 `$frame` 和 `$metadata`。选择一个经检查空闲的本地 TCP 端口 `$port`，启动后打开终端实际打印的本机地址。

```powershell
python calibration_stage1/server.py --frame $frame --metadata $metadata --port $port
```

1. 核对相机、原图和尺寸。用“适配”看全图，按需要切换至 100% 或 200% 放大边缘。
2. 点“新建车道”，填写车道名，沿同一条车道的路面边缘依次点击顶点，依次绕一圈。点“完成 mask”闭合多边形。每条车道各做一次，边缘应围住要定位的区域。
3. 点“点选标定点”，选择以后能在现场测量资料中精确辨认的路面细节，如标线角点。按编号核对列表中的 `X` 和 `Y`。坐标原点在原图左上，向右、向下为正。
4. 至少六个拟合点应分散在道路近、中、远处及不同车道，另留独立检查点。六点整齐排列成两行三列会使二次拟合退化。后续才逐点匹配 HK_E、HK_N。
5. 点“保存标注”，看到新的保存版本后可刷新复核。零点或少于六点均可保存；新车道轮廓须先完成或取消再保存。若另一窗口先保存，先导出本窗口标注留底，再重新加载并合并所需改动。

### 输出与复查

- `data/<相机编号>/capture-*/` 保留每次采集的原图和 `metadata.json`。
- `data/<相机编号>/annotations/<图像SHA256>/revision-*.json` 保存该底图的各次标注。同图重开时读取最新版本，可查看旧版本核对改动。不同相机即使底图字节相同也不共用历史；已有 3149 的路径保持不变。
- 每个版本记录相机、图像、时间、CRS、车道的像素多边形以及 `{id, x, y}` 标定点。EPSG:2326 与 EPSG:4326 记录为后续米制与经纬度坐标系，本阶段输出数值均为原图像素。
- 现场图像及数据目录由本文件夹的 `.gitignore` 排除。停止前台服务可按 Ctrl+C，重新启动同一底图可继续之前的标注。

在仓库根运行 `python -m unittest discover -v -s calibration_stage1/tests` 可用临时样图验证图像导入、HTTP 保存与恢复，以及错误输入处理。

## 每小时检查

检查 cam2756、cam3151、cam3150 的流程见 [HOURLY_FRAME_CHECK.md](HOURLY_FRAME_CHECK.md)。Orca 自动化任务 ID 为 `787301e5-05ae-46cd-bcf3-baa1a6dacc66`，按香港时间每小时整点检查，结果在该任务运行记录及根目录 `logs/hourly-frame-check/`。任务配置验收记录为 `logs/hourly-frame-check-setup/task.json`；是否启用和下一次时间应从 Orca 重新读回。本地电脑和 Orca 运行、SSH 及目标服务可达是执行前提。
