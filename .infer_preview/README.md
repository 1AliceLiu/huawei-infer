# huawei-traffic-infer 临时分类预览（生产预览转发版）

启动：2026-12-08 13:55 (+08:00)  
镜像：`huawei-traffic:range-20261203`  
容器：`huawei-traffic-infer`（`--rm`，关闭网页 20 秒后自动退出并释放端口）

## 为什么改成转发

第一版容器自己拉两路 RTSP，与生产争同一条 NVR 连接：两边互相踢流，
预览冻在最后一帧，生产 14256/14258 也一起掉到 0–6 fps。
停掉容器 12 秒后生产全部恢复 22–23 fps，确认是并发拉流导致。

现版本**不再新增任何摄像头连接**：容器读取生产已有预览流
（`http://192.168.1.25:18096/stream/{index}`），解码后叠加标定几何，
再用自己的端口输出。检测框来自生产推理，ROI/终点线/分类 ROI 由本容器叠加。

## 访问

- 预览页：http://192.168.1.25:28099/
- 端口：仅 28099（生产用 18090/18096-18098）
- 相机：14258、14245（`camera_regions.json` 中仅有的带 `class_roi` 的当前相机）

画面内容：绿 ROI、橙 FINISH + A/B、淡蓝方向箭头、品红 CLASS ROI（半透明填充）、
生产侧检测框（类别 + 置信度）、左上角 NvDCF 帧率。

## 验证记录（2026-12-08）

- 转发帧率约 7–8 fps，`/health` 两路 `age_s < 0.2`。
- 断开预览连接后 `viewers` 正确归零（用 `select` 检测对端 FIN，修复了第一版的计数泄漏）。
- 最后一个连接断开后 26 秒：容器消失、`ss -ltn` 无 28099，端口释放。
- 生产：`healthy=true`、`source_errors=0`，14256/14258/14245 均 23 fps。

## 文件

- `run_preview.sh`：启动脚本（唯一入口）
- `preview_proxy.py`：转发 + 叠加 + 自动退出
- `config/cameras.json`：相机名、生产预览索引、标定 key 用的源 URL
- `config/calibration.json`：`camera_regions.json` 副本
- `frames/annotated_*.jpg`：生产帧叠加后的静态样张
- `frames/relay_0.jpg`：转发链路实测抓帧
- `logs/worker-20261208-1352.log`：第一版直连拉流的掉流日志（证据）
- `deepstream_worker.py`、`realtime_web.py`、`build_preview.py`：
  第一版「容器自己推理」的补丁，已停用，保留备查

## 停止

```bash
docker rm -f huawei-traffic-infer
```

## 限制

- 检测框来自生产推理；如果要验证本仓库新代码的推理结果，需要在维护窗口
  用容器自己拉流（会短暂影响生产）。
- 生产预览重启或源地址变化时，转发的 `iter_mjpeg` 会自动重连；接口地址变化需改 `run_preview.sh`。
