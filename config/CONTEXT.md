# 配置 — 源列表与基础标定

保存 worker 启动时只读加载的本地配置，内容可能包含敏感源地址。

## Inputs

- Working（本次）：`sources.txt`
- Working（本次）：`calibration_base.json`
- Working（本次）：`calibration_overrides.json`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../compose.yaml`
- Reference（稳定参考）：`../region_calibration.py`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 修改前核对路数、顺序、camera key 与现有标定关系。
2. 按完整规则处理备份、权限和生效方式；不把真实源 URL 写入提交或日志。

## Outputs

三份本地配置文件；容器内只读挂载到 /config。

## Check

维护者核对配置解析、标定校验及相机顺序；涉及实际生效时另核对运行进程。

## 边界与引用

目录受现有 .gitignore 排除；本次只新增契约，未修改配置。运行时覆盖见 [runtime](../runtime/CONTEXT.md)。
