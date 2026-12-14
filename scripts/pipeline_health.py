"""Ringkasan kesehatan pipeline.

Jalankan:  python -m scripts.pipeline_health
"""

import json
from datetime import date
from pathlib import Path

import duckdb

from src.ingestion import firms, gfw
from src.ingestion.http_client import FetchError, fetch

QUOTA_URL = "https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY="


def main():
    print("== 5 run terakhir ==")
    history = Path("data/monitoring/runs.jsonl")
    if history.exists():
        for line in history.read_text().splitlines()[-5:]:
            r = json.loads(line)
            rows = (r["warehouse"] or {}).get("fact_hotspot")
            print(f"  {r['run_id'][:35]:<35} {r['state']:<8} {r['duration_s']}s  "
                  f"fact_hotspot={rows}  gagal={r['failed_tasks'] or '-'}")
    else:
        print("  belum ada catatan run")

    print("\n== Kesegaran data (watermark) ==")
    for name, module in [("FIRMS", firms), ("GFW", gfw)]:
        mark = module.read_watermark()
        age = f"{(date.today() - mark).days} hari lalu" if mark else "-"
        print(f"  {name:<6} {mark} ({age})")

    print("\n== Data dikarantina ==")
    for source in ("firms", "gfw"):
        path = Path(f"data/quarantine/{source}.parquet")
        if path.exists():
            count = duckdb.execute(f"SELECT count(*) FROM '{path}'").fetchone()[0]
            print(f"  {source:<6} {count} baris")

    print("\n== Kuota API FIRMS ==")
    try:
        status = json.loads(fetch(QUOTA_URL + firms.api_key(), tries=2, timeout=30))
        print(f"  terpakai {status['current_transactions']} dari "
              f"{status['transaction_limit']} per {status['transaction_interval']}")
    except (FetchError, ValueError, KeyError) as err:
        print(f"  tidak bisa dibaca ({type(err).__name__})")

    print("\n== 5 alert terakhir ==")
    alerts = Path("data/monitoring/alerts.log")
    lines = alerts.read_text(encoding="utf-8").splitlines()[-5:] if alerts.exists() else []
    for line in lines or ["belum ada alert"]:
        print(f"  {line[:150]}")


if __name__ == "__main__":
    main()
