# ICM 工具 — 链接与输入路径检查

复用技能自带标准库检查器，不引入额外依赖。

## Inputs

- Working（本次）：`../AGENTS.md`
- Working（本次）：`../CONTEXT.md`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`links.py`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 从仓库根运行 python3 -I _tools/links.py，将实际输出和退出码写入任务证据。
2. 脚本默认跳过隐藏目录；另外核对 .infer_preview 与 .repro 契约的全部链接和输入。
3. 脚本检查路径存在，不验证 Markdown 锚点、服务可用性或模型正确性。

## Outputs

任务证据目录中的 links.txt 及 check.md；不生成手工维护的重复文件索引。

## Check

执行 links.py 并核对隐藏契约；结果写入该任务 check.md，首行为 pass 或 fail: 原因。

## 边界与引用

links.py 原样来自 icm-architect/scripts/links.py；源脚本与部署副本的 SHA256 写入本次证据。
