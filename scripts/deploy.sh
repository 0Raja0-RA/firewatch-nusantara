#!/usr/bin/env bash
# Deploy (atau perbarui) stack Firewatch dengan Docker Compose, lalu pastikan sehat.
#   bash scripts/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  sed "s/^AIRFLOW_UID=.*/AIRFLOW_UID=$(id -u)/" .env.example > .env
  echo "PERINGATAN: .env dibuat dari .env.example, isi API key sebelum menjalankan DAG"
fi
mkdir -p logs data

docker compose build
docker compose run --rm airflow-init
docker compose up -d airflow-webserver airflow-scheduler

echo "Menunggu Airflow sehat..."
for _ in $(seq 1 60); do
  if curl -fs http://127.0.0.1:8080/health 2>/dev/null \
       | python3 -c 'import json,sys; h=json.load(sys.stdin); sys.exit(0 if all(h[k]["status"]=="healthy" for k in ("metadatabase","scheduler")) else 1)' 2>/dev/null \
     && docker compose exec -T airflow-scheduler airflow dags list 2>/dev/null | grep -q firewatch_pipeline; then
    docker compose ps
    echo "Deploy berhasil: http://localhost:8080"
    exit 0
  fi
  sleep 5
done
echo "Deploy gagal: Airflow tidak sehat atau DAG tidak termuat" >&2
exit 1
