# 前端 — 标定与分类 ROI

维护由 realtime_web.py 提供的标定页面和交互。

## Inputs

- Working（本次）：`calibration.html`
- Working（本次）：`calibration.js`
- Working（本次）：`class_roi.html`
- Working（本次）：`class_roi.js`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../realtime_web.py`
- Reference（稳定参考）：`../region_calibration.py`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 检查前端字段与服务端标定校验、camera key 的约定。
2. 交互修改同时核对服务端测试、键盘操作和输入校验。

## Outputs

静态页面和脚本；页面保存的标定由运行时目录持久化。

## Check

维护者核对标定接口相关测试，并在涉及交互时验证实际页面的读取、编辑和保存。

## 边界与引用

修改静态文件会影响 Dockerfile 的 web COPY；持久化说明见 [runtime](../runtime/CONTEXT.md)。
