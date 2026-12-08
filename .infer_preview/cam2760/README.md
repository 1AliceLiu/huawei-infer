# cam2760 预览 + 标定编辑器（huawei-traffic-infer）

启动：2026-12-08 14:13 (+08:00)  
镜像：`huawei-traffic:range-20261203`  
容器：`huawei-traffic-infer`（`--rm`，关闭全部页面 20 秒后自动退出并释放端口）

## 地址

- 预览：http://192.168.1.25:28099/
- 标定 ROI / finish / 方向：http://192.168.1.25:28099/calibrate/0
- 标定分类 ROI：http://192.168.1.25:28099/class-roi/0
- 端口：仅 28099（生产用 18090 / 18096-18098）

## 相机

cam2760 = 生产 source #03 / `14254`（画面 OSD 2760）。

## 数据流

```
生产 worker /stream/3 (HTTP MJPEG, 960x540, 含检测框)
        └── 本容器解码 → 叠加沙盒标定 → /stream/0
生产 worker /snapshot/3 (HTTP, 1920x1080 原始帧, 无检测框)
        └── 编辑器底图 /calibration-frame/0
```

不新增摄像头连接；生产仍只拉原有 14 路。

## 编辑与保存

- 编辑器复用项目自带 `web/calibration.{html,js}`、`web/class_roi.{html,js}`。
- 保存接口 `/api/calibration/0`、`/api/class-roi/0` 由本容器实现，写入
  **`cam2760/config/calibration.json`**（沙盒文件），生产标定完全不动。
- 保存后下一帧即生效，预览页无需重启；`/api/calibration/0` 可读回当前几何。
- 服务端用 `region_calibration.validate_calibration` 校验；非法几何返回 400。

## 验证记录

- 编辑器三件套与底图：`/calibrate/0` 200、`/class-roi/0` 200、`/calibration-frame/0`
  返回 1920x1080 无框原始帧。
- 保存测试：合法几何 200 且落盘；非法几何 400；分类 ROI 合并保存 200。
- 保存后的测试几何在预览流中即时生效（抓帧 `frames/test_geo.jpg`，ROI/FINISH/方向/CLASS ROI 均呈现）。
- 断开连接 26 秒后容器消失、28099 释放；随后已重启干净实例。
- 生产：`healthy=true`、`source_errors=0`、14254 23 fps。

## 文件

- `run_preview.sh`：启动脚本
- `config/cameras.json`：相机名 / 生产预览索引 / 标定 key 的源 URL
- `config/calibration.json`：当前沙盒标定（编辑器保存目标）
- `frames/editor_bg.jpg`：编辑器底图
- `frames/test_geo.jpg`：保存流程验证抓帧
- 复用 `../preview_proxy.py`：转发 + 叠加 + 编辑器接口 + 自动退出

## 注意

- 这里保存的几何只在本沙盒生效。要上生产，需要另走生产变更流程（写
  `docker/config`/`runtime` 并重建或重启 worker），本次未做。
- 预览页和编辑器都关掉后 20 秒容器退出；只关其中一个会继续运行。
- 立即停止：`docker rm -f huawei-traffic-infer`
