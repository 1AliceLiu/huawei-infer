# 测试 — 相关行为回归

按改动范围运行已存在的 unittest 测试。

## Inputs

- Working（本次）：`../deepstream_worker.py`
- Working（本次）：`../traffic_api.py`
- Working（本次）：`../traffic_count.py`
- Working（本次）：`../region_calibration.py`
- Working（坐标模块）：`../coordinate_trans/calibration.py`、`../coordinate_trans/runtime.py`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../docs/VERIFICATION.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 先选择对应 test_*.py；环境依赖和跳过原因必须记录。坐标测试使用 coordinate_trans/requirements.txt 中的依赖，命令为 python -m unittest discover -s tests -p 'test_coordinate_*.py' -v。
2. 需要全量回归时，在依赖齐备的环境从仓库根运行 python3 -m unittest discover -s tests -p 'test_*.py' -v。

## Outputs

当次测试输出及退出码，保存在根 logs/ 的任务证据目录。

## Check

自动回归结果写到该任务的 check.md，首行为 pass 或 fail: 原因，注明实际运行、失败和跳过数。

## 边界与引用

历史 VERIFICATION 不是此次测试结果；本次文档整理不重跑 GPU/视频集成测试。
