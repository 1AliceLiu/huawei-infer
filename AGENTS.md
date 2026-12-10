# huawei-infer — 项目入口

本仓库是车辆检测、跟踪、计数和标定的 DeepStream 推理 worker。

开始任何任务前，必须先读取并遵守[完整行为规范](_shared/agent-rules.md)。
该文件完整保留原 AGENTS.md 的全部规则；本入口只提供导航。

## 按任务读取

| 任务 | 先读 |
| --- | --- |
| 项目结构、维护步骤、改动影响 | [系统上下文](CONTEXT.md) |
| 构建、Compose、推理配置 | [部署契约](deploy/CONTEXT.md) |
| 源列表、基础/覆盖标定 | [配置契约](config/CONTEXT.md) |
| engine、权重、类别 | [模型契约](models/CONTEXT.md) |
| 像素/米制/经纬度坐标 | [坐标契约](coordinate_trans/CONTEXT.md) |
| 页面标定、分类 ROI | [前端契约](web/CONTEXT.md) |
| 页面保存的标定 | [运行时契约](runtime/CONTEXT.md) |
| 事件库、持久化 | [数据契约](data/CONTEXT.md) |
| 测试与回归 | [测试契约](tests/CONTEXT.md) |
| 在线 dashboard、辅助脚本 | [脚本契约](scripts/CONTEXT.md) |
| 临时转发预览 | [旧预览契约](.infer_preview/CONTEXT.md) |
| 复现沙盒 | [复现契约](.repro/CONTEXT.md) |
| 部署说明与历史基线 | [文档目录](docs/CONTEXT.md) |
| 历史构建、测试证据 | [验证目录](verification/CONTEXT.md) |
| 变更记录和本次整理证据 | [日志目录](logs/CONTEXT.md) |
| ICM 链接检查 | [工具契约](_tools/CONTEXT.md) |

只读取当前任务的契约和明确输入；执行前检查当前 Git 与运行现场。
目录、容器状态和历史报告都有时间边界，不能把历史检查当作当前通过。
