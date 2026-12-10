# 验证产物 — 历史构建与回归

保留原提取验证的配置副本、命令输出及退出结果。

## Inputs

- Working（本次）：`compose.override.yaml`
- Working（本次）：`unit_tests.log`
- Working（本次）：`docker_build.log`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../docs/VERIFICATION.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 从历史报告核对时间、源码版本、配置覆盖和验证容器。
2. 不把旧日志作为新修改的通过证据；新的验证写入根 logs/ 独立目录。

## Outputs

已有构建日志、测试日志、健康快照及配置副本。

## Check

维护者核对报告所引用产物存在且属于同一历史验证；未重跑的检查明确标记。

## 边界与引用

本目录已被现有 .gitignore 排除；配置副本与样张不迁移。
