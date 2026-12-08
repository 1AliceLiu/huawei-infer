#!/usr/bin/env bash
# cam2760（生产 source #03 / 14254）预览 + 沙盒标定编辑器
# 端口 28099（生产用 18090/18096-18098），无新增摄像头拉流；关网页 20s 后自动退出并释放端口
# 标定只写 cam2760/config/calibration.json，不写生产
set -euo pipefail
S=/home/pzq/huawei-infer/.infer_preview
C=$S/cam2760
NAME=huawei-traffic-infer

docker rm -f "$NAME" >/dev/null 2>&1 || true
chown -R 10001:10001 "$C"/config
chmod 775 "$C"/config
chmod 664 "$C"/config/*.json

docker run -d --rm --name "$NAME" --init \
  -p 0.0.0.0:28099:8000 \
  -v "$S"/preview_proxy.py:/app/preview_proxy.py:ro \
  -v /home/pzq/projects/huawei/region_calibration.py:/app/region_calibration.py:ro \
  -v /home/pzq/projects/huawei/web:/app/web:ro \
  -v "$C"/config:/config \
  huawei-traffic:range-20261203 \
  python3 -u /app/preview_proxy.py --host 0.0.0.0 --port 8000 \
    --production http://192.168.1.25:18096 \
    --cameras /config/cameras.json --calibration /config/calibration.json
