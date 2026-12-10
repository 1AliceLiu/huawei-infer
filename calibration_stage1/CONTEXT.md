# 相机原图标注

- [现场操作](README.md)覆盖原始帧导入、逐车道绘制、原图像素点选和版本位置。
- [原图采集](capture.py)按明确原图源及 `--camera-id` 保存图像字节和元数据。[本机服务](server.py)核对相机、图像哈希和尺寸，按标注版本写入本目录的 data/<相机编号>/；3149 旧目录不变。
- [worker 取帧](acquire_3149.py)保留旧入口名，支持显式相机编号，完整匹配编号并检查帧时效，不新增 RTSP 读流。
- [页面](index.html)、[交互](app.js)和[样式](style.css)共用同一原图坐标。源 CRS 和目标 CRS 见[坐标契约](../coordinate_trans/CONTEXT.md)。
- 运行 python -m unittest discover -v -s calibration_stage1/tests 验证 [HTTP 接口](tests/test_server.py)与[采集](tests/test_capture.py)。任务证据写入仓库根 logs/ 下当次任务目录。
- [每小时检查流程](HOURLY_FRAME_CHECK.md)监测 2756、3151、3150 的当前帧和清晰度；调度状态以 Orca 自动化任务读回为准，不凭文档认定正在运行。
