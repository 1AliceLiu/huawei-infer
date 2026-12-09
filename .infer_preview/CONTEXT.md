# 旧预览 — 转发、补丁与证据

保存临时转发预览入口及早期推理尝试，避免与当前 dashboard 混淆。

## Inputs

- Working（本次）：`run_preview.sh`
- Working（本次）：`preview_proxy.py`
- Working（本次）：`config/cameras.json`
- Working（本次）：`config/calibration.json`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`README.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 先读本目录 README 与启动脚本，查询是否有对应容器，再决定维护范围。
2. 转发入口使用已有生产预览，不启动额外 RTSP 连接。
3. 早期 deepstream_worker.py、realtime_web.py、build_preview.py 为历史补丁，未验证前不当作当前 worker 源码。

## Outputs

转发预览、frames/ 样张、verify/ 证据、backup_infer/ 配置备份；docker-config/ 为历史工具状态。

## Check

维护者核对选定入口实际的容器、源接口和自动退出行为；仅文档整理不启动该预览。

## 边界与引用

run_preview.sh 固定引用本目录；备份、数据库和样张保留原位。当前在线 dashboard 见 [scripts](../scripts/CONTEXT.md)。
