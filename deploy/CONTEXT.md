# 部署 — 镜像与推理配置

维护 worker 的构建与容器部署输入。

## Inputs

- Working（本次）：`../Dockerfile`
- Working（本次）：`../compose.yaml`
- Working（本次）：`deepstream/primary.txt`
- Working（本次）：`deepstream/yolo_parser.cpp`
- Reference（稳定参考）：`../_shared/agent-rules.md`
- Reference（稳定参考）：`../README.md`

只读取本契约及当前任务所需输入；不加载全部模型、数据库、日志或其他阶段的样张。

## Process

1. 源码由 Dockerfile 的 COPY 明确列出，移动文件前先搜索全部引用。
2. primary.txt 的 engine/parser 路径与构建期输出、模型挂载保持一致。
3. 按 [部署流程](../docs/DEPLOYMENT.md)运行 `python3 scripts/check_deployment.py`，再由 `sh scripts/deploy.sh` 执行受保护的构建与测试 worker 启动；不操作生产项目。

## Outputs

构建文件、nvinfer 配置和 parser 源码；libyolo_parser.so、tracker.yml 是镜像构建产物。

## Check

先通过部署预检，再按部署文档逐路验收；预检通过不代表达到 20 FPS。自动检查结果写入当前任务 logs/ 证据目录的 check.md。

## 边界与引用

worker 的宿主机挂载来自本仓库 config/models/runtime/data；移动它们会影响容器挂载。

原始流分发候选配置和检查入口见[部署文档第 8 节](../docs/DEPLOYMENT.md)。服务空闲运行不代表采集隔离与实流验收已通过。
