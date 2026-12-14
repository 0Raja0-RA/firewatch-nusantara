#!/usr/bin/env bash
# Jalankan uji DAG di image Airflow yang sama dengan yang dipakai scheduler.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm --no-deps \
  -v "$PWD/tests:/opt/firewatch/tests:ro" \
  -v "$PWD/dags:/opt/firewatch/dags:ro" \
  airflow-scheduler bash -c \
  "pip install -q pytest==9.2.0 && cd /opt/firewatch && python -m pytest tests/dags -v -p no:cacheprovider"
