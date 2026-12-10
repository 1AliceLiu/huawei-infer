# huawei-infer — 系统上下文与改动路由

形式：小型 ICM System map。代码是行为事实来源，契约说明去哪里读、什么改动会影响谁。
文件盘点基于 2026-12-08 的 master / d96e1af；实际运行状态以当次读取为准。

## Inputs

- Reference（稳定规则）：`_shared/agent-rules.md`
- Reference（维护入口）：`README.md`
- Working（本次改动）：先选下表一行，再读对应源文件和测试，禁止整仓加载。

## Process

1. 用 `git status --short --branch` 确认现场，区分现有修改与本次修改。
2. 按下表选择契约；搜索源文件的调用方、测试和配置后再修改。
3. 使用所选契约的 Check；失败即停止依赖该输出的后续步骤。

| 改动对象 | 第一阶影响与应读入口 |
| --- | --- |
| 推理入口/时钟/弱续跟 | [deepstream_worker.py](deepstream_worker.py)、[适配器](deepstream_adapter.py)、[弱续跟](deepstream_weak.py)、[部署](deploy/CONTEXT.md)、[测试](tests/CONTEXT.md) |
| 过线与类别投票 | [traffic_count.py](traffic_count.py)、调用它的 [traffic_api.py](traffic_api.py)、[record_traffic.py](record_traffic.py)、[测试](tests/CONTEXT.md) |
| 事件存储/HTTP API | [traffic_api.py](traffic_api.py)、[realtime_web.py](realtime_web.py)、[data](data/CONTEXT.md)、[scripts](scripts/CONTEXT.md) |
| 标定与类别 ROI | [region_calibration.py](region_calibration.py)、[realtime_web.py](realtime_web.py)、[config](config/CONTEXT.md)、[runtime](runtime/CONTEXT.md)、[web](web/CONTEXT.md) |
| 镜像/parser/模型路径 | [Dockerfile](Dockerfile)、[compose.yaml](compose.yaml)、[deploy](deploy/CONTEXT.md)、[models](models/CONTEXT.md) |
| 像素到米制/经纬度 | [坐标契约](coordinate_trans/CONTEXT.md)、[标定说明](docs/COORDINATE_CALIBRATION.md)、[运行说明](docs/COORDINATE_RUNTIME.md)、[测试](tests/CONTEXT.md) |
| dashboard | [scripts/preview_dashboard.py](scripts/preview_dashboard.py)、[脚本契约](scripts/CONTEXT.md)；它是独立容器直接挂载的脚本 |
| 旧预览/复现 | [.infer_preview](.infer_preview/CONTEXT.md)、[.repro](.repro/CONTEXT.md)；先确认其运行状态和固定路径 |
| 规则/文档 | [完整规则](_shared/agent-rules.md)、[docs](docs/CONTEXT.md)、[工具](_tools/CONTEXT.md) |

## Outputs

代码/规则保留在各自拥有事实的原文件；本次验证证据写入根 logs/ 下的独立任务目录。
历史运行结论只链接其报告，不复制为新的当前状态。

## Check

维护者依据所选契约核对实际 diff、相应检查和证据，确认调用关系完整后再交付。
自动检查须在对应证据目录写 check.md，首行为 pass 或 fail: 原因；未执行项单列。

## 结构选择与边界

- 按职责保留现有目录；这不是按目录顺序执行的流水线，不强加编号。
- 规模较小，使用本路由及现有目录契约，不增加 objects/processes/effects 卡片树或重复索引。
- 稳定规则位于 _shared/；代码/配置/模型是运行输入；data/runtime/logs/验证样张是运行产物。
- 旧目录混有配置、脚本和历史产物。因固定路径及复现价值保留原位，由契约区分用途。
- .orca/ 由工具管理，有独立规则，不参与本次整理；既有 .orca/drops/AGENTS.md 不迁移。
- .repro/run_repro.sh 仍引用 /home/pzq/projects/huawei，属于既有外部依赖，未满足项目自管文件归仓规则；此文档整理不修复该历史脚本，不能把它当作独立部署入口。
- 本次恢复备份是受限审计证据，允许保留规则原件副本；日常规则的唯一维护位置是 _shared/agent-rules.md。
