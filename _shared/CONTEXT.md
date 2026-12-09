# 稳定规则 — 唯一维护位置

保存跨任务适用的完整行为规范；根入口只路由。

## Inputs

- Working（本次）：`agent-rules.md`
- Reference（稳定参考）：`../AGENTS.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 按授权修改完整规则，保留安全边界与恢复要求。
2. 如导航目标变化，同步根 AGENTS.md 的链接。

## Outputs

[agent-rules.md](agent-rules.md)；不在其他日常文档复制规则全文。

## Check

维护者核对规则 diff、入口链接和授权范围。
