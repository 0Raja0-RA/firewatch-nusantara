#!/usr/bin/env bash
# Jalankan uji DAG di image Airflow yang sama dengan yang dipakai scheduler.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs data  # bila dibuat Docker, pemiliknya root dan Airflow gagal menulis
docker compose run --rm --no-deps -e CONNECTION_CHECK_MAX_COUNT=0 \
  -v "$PWD/tests:/opt/firewatch/tests:ro" \
  -v "$PWD/dags:/opt/firewatch/dags:ro" \
  airflow-scheduler bash -c \
  "pip install -q pytest==9.2.0 && cd /opt/firewatch && python -m pytest tests/dags -v -p no:cacheprovider"
