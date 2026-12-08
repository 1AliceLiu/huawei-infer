#!/usr/bin/env bash
# 临时分类预览：huawei-traffic-infer（转发生产预览 + 叠加标定，零新增摄像头拉流）
# 端口 28099（生产用 18090/18096-18098）；关闭网页 20s 后自动退出并释放端口
set -euo pipefail
S=/home/pzq/huawei-infer/.infer_preview
NAME=huawei-traffic-infer

docker rm -f "$NAME" >/dev/null 2>&1 || true

docker run -d --rm --name "$NAME" --init \
  -p 0.0.0.0:28099:8000 \
  -v "$S"/preview_proxy.py:/app/preview_proxy.py:ro \
  -v "$S"/config/cameras.json:/config/cameras.json:ro \
  -v "$S"/config/calibration.json:/config/calibration.json:ro \
  huawei-traffic:range-20261203 \
  python3 -u /app/preview_proxy.py --host 0.0.0.0 --port 8000 \
    --production http://192.168.1.25:18096 \
    --cameras /config/cameras.json --calibration /config/calibration.json
