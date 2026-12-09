# 辅助脚本 — 对比、接收与在线预览

维护与 worker 接口关联的辅助脚本。

## Inputs

- Working（本次）：`compare_deepstream.py`
- Working（本次）：`receive_traffic_counts.py`
- Working（本次）：`preview_dashboard.py`
- Working（本次）：`check_deployment.py`
- Working（本次）：`deploy.sh`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../traffic_api.py`
- Reference（稳定参考）：`../realtime_web.py`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 先搜索 tests/ 的脚本导入与 HTTP 调用方，再更改参数或返回格式。
2. dashboard 转发 worker 已有 HTTP 流，不把它改成额外摄像头拉流。

## Outputs

各脚本的源码及对应测试结果；dashboard 提供预览页面和 API 代理。

## Check

维护者核对相关测试和 HTTP 接口行为；移动 dashboard 前必须同步实际容器挂载。

## 边界与引用

2026-12-08 盘点：huawei-infer-preview 直接只读挂载 preview_dashboard.py。它是当前在线 dashboard；.infer_preview/run_preview.sh 是另一个历史入口。

部署入口：[预检与启动流程](../docs/DEPLOYMENT.md)。check_deployment.py 只读核验配置和端口；deploy.sh 仅在检查通过后构建并启动本项目 worker。

原始流分发候选配置和检查入口见[部署文档第 8 节](../docs/DEPLOYMENT.md)。服务空闲运行不代表采集隔离与实流验收已通过。
