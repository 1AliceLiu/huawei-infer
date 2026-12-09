# 模型 — engine、权重与类别

保存本地运行模型及可追溯清单。

## Inputs

- Working（本次）：`best_b10.engine`
- Working（本次）：`best.pt`
- Working（本次）：`classes.json`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`manifest.json`
- Reference（稳定参考）：`README.md`
- Reference（稳定参考）：`../deploy/deepstream/primary.txt`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 读取 manifest 和本目录 README，核对 engine 对 GPU/TensorRT 的约束。
2. 模型替换按完整规则独立验证；不把新设备上的 engine 可用性当作已有事实。

## Outputs

运行模型与类别映射；manifest 维护对应哈希/大小。

## Check

按根 README 的哈希校验核对 manifest；需要替换模型时另做硬件推理验证。

## 边界与引用

worker 只读挂载到 /app/models；不移动模型目录或提交本地大文件。
