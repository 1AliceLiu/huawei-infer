# 文档 — 使用说明与历史基线

引导读取已有说明和保留原时间边界的历史证据。

## Inputs

- Working（本次）：`../README.md`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`BASELINE.md`
- Reference（稳定参考）：`INVENTORY.md`
- Reference（稳定参考）：`VERIFICATION.md`
- Reference（稳定参考）：`DEPLOYMENT.md`
- Reference（坐标转换）：`COORDINATE_CALIBRATION.md`、`COORDINATE_RUNTIME.md`、`COORDINATE_STATUS.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 部署操作从根 README 开始。
2. 读取历史清单和验证报告时保留日期、版本，不据此宣称当前资产或服务相同。
3. 新现场结论写当次 logs/ 报告，已有历史报告不覆盖。

## Outputs

事实继续归属原文档；本契约仅路由。

## Check

维护者跟随下列链接，核对来源日期与当前任务基线。

## 边界与引用

[部署说明](../README.md)；[历史文件清单](INVENTORY.md)；[提取基线](BASELINE.md)；[历史验证](VERIFICATION.md)；[当次记录](../logs/CONTEXT.md)。

当前部署与逐路检测目标以 [DEPLOYMENT.md](DEPLOYMENT.md) 为准，历史验证记录不代表新流程已完成长期压测。
