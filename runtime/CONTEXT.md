# 运行时 — 页面保存的标定

保存容器可写的页面标定覆盖；允许初始为空。

## Inputs

- Working（本次）：`../config/calibration_base.json`
- Working（本次）：`../config/calibration_overrides.json`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../compose.yaml`
- Reference（稳定参考）：`../region_calibration.py`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 有效标定由基础、覆盖和页面保存的运行时文件共同决定。
2. 保留 UID 10001 的读写权限；修改和恢复前检查并发页面编辑。

## Outputs

camera_regions.json（保存后生成）；不把空目录误判为缺失部署输入。

## Check

维护者在涉及标定变更时核对页面保存后读回及重建后的持久化。

## 边界与引用

当前文件是否存在以磁盘为准；不要从旧备份覆盖后续编辑。[前端](../web/CONTEXT.md)。
