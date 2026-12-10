# 事件数据 — SQLite 持久化

保存 worker 写入的交通事件数据库及 SQLite WAL 文件。

## Inputs

- Working（本次）：`../traffic_api.py`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../compose.yaml`
- Reference（稳定参考）：`../README.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 核对 events.sqlite3 的挂载源和容器 UID 10001 的写权限。
2. 在线备份使用 SQLite backup API；不得单独复制活跃主文件作为一致备份。
3. 恢复须保护新事件与现有 COUNTING_SINCE；不把旧库直接覆盖当前库。

## Outputs

events.sqlite3 与 SQLite 管理的 -wal/-shm；运行数据保持本地。

## Check

维护者在数据库变更时验证备份可读、事件查询及写入；本次只核对路径和挂载，不要求活动库哈希固定。
