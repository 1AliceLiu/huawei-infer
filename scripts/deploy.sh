#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python3 scripts/check_deployment.py
docker compose build worker
# The build can take time; recheck current ports, production inputs and configuration.
python3 scripts/check_deployment.py
docker compose up -d --no-build --wait worker
