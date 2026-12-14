"""Ingestion agregat GFW integrated alerts per kabupaten/kota ke Parquet.

Grain: kabupaten x tanggal x confidence. Contoh:
  python -m src.ingestion.gfw --start 2026-08-01 --end 2026-08-29 --regions Ketapang Sintang
  python -m src.ingestion.gfw --start 2026-08-01 --end 2026-08-29    # semua wilayah
  python -m src.ingestion.gfw                                        # incremental
"""

import argparse
import csv
import json
import logging
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb

from src.ingestion.http_client import FetchError, fetch

log = logging.getLogger("ingestion.gfw")

QUERY_URL = "https://data-api.globalforestwatch.org/dataset/gfw_integrated_alerts/latest/query/json"
BOUNDARY_META = "https://www.geoboundaries.org/api/current/gbOpen/IDN/ADM2/"
BOUNDARY_FILE = Path("data/reference/idn_adm2.geojson")
RAW_DIR = Path("data/raw/gfw")
STATE_FILE = Path("data/state/gfw_watermark.json")
LOOKBACK_DAYS = 30  # alert bisa terlambat dan confidence bisa direvisi
WORKERS = 4  # rate limit GFW tidak dipublikasikan, jadi paralelisme dibuat kecil
FIELDS = ["region_id", "region_name", "alert_date", "confidence",
          "pixel_count", "area_ha", "ingested_at"]


def api_key():
    key = os.getenv("GFW_API_KEY")
    if not key and Path(".env").exists():
        for line in Path(".env").read_text().splitlines():
            if line.startswith("GFW_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        raise SystemExit("GFW_API_KEY belum diset")
    return key


def load_regions(names=None):
    """Batas ADM2 diunduh sekali lalu dipakai dari cache."""
    if not BOUNDARY_FILE.exists():
        meta = json.loads(fetch(BOUNDARY_META))
        body = fetch(meta["simplifiedGeometryGeoJSON"])
        BOUNDARY_FILE.parent.mkdir(parents=True, exist_ok=True)
        BOUNDARY_FILE.write_bytes(body)
    features = json.loads(BOUNDARY_FILE.read_text())["features"]
    if names:
        wanted = {n.lower() for n in names}
        features = [f for f in features if f["properties"]["shapeName"].lower() in wanted]
        missing = wanted - {f["properties"]["shapeName"].lower() for f in features}
        if missing:
            raise SystemExit(f"Wilayah tidak ditemukan: {sorted(missing)}")
    return features


def query_region(key, feature, start, end):
    sql = (
        "SELECT gfw_integrated_alerts__date, gfw_integrated_alerts__confidence, "
        "COUNT(*), SUM(area__ha) AS area_ha FROM results "
        f"WHERE gfw_integrated_alerts__date >= '{start}' "
        f"AND gfw_integrated_alerts__date <= '{end}' "
        "GROUP BY gfw_integrated_alerts__date, gfw_integrated_alerts__confidence"
    )
    body = json.dumps({"sql": sql, "geometry": feature["geometry"]}).encode()
    headers = {"x-api-key": key, "Content-Type": "application/json"}
    data = json.loads(fetch(QUERY_URL, data=body, headers=headers))["data"]
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    props = feature["properties"]
    return [
        {
            "region_id": props["shapeID"],
            "region_name": props["shapeName"],
            "alert_date": row["gfw_integrated_alerts__date"],
            "confidence": row["gfw_integrated_alerts__confidence"],
            "pixel_count": row["count"],
            "area_ha": row["area_ha"],
            "ingested_at": stamp,
        }
        for row in data
    ]


def merge_region(region_id, rows, start, end):
    """Ganti baris pada rentang [start, end] saja, sehingga run ulang tidak menduplikasi."""
    target = RAW_DIR / f"region_id={region_id}.parquet"
    kept = []
    if target.exists():
        cursor = duckdb.execute(
            f"SELECT {', '.join(FIELDS)} FROM read_parquet('{target}', hive_partitioning=false) "
            "WHERE alert_date < ? OR alert_date > ?",
            [str(start), str(end)],
        )
        kept = [dict(zip(FIELDS, values)) for values in cursor.fetchall()]
    merged = kept + rows
    if not merged:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".csv", newline="", delete=False) as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(merged)
    tmp = target.with_suffix(".tmp")
    try:
        duckdb.execute(
            f"COPY (SELECT * FROM read_csv('{fh.name}', header=true, all_varchar=true)) "
            f"TO '{tmp}' (FORMAT parquet)"
        )
        tmp.replace(target)
    finally:
        os.unlink(fh.name)


def read_watermark():
    if STATE_FILE.exists():
        return date.fromisoformat(json.loads(STATE_FILE.read_text())["last_date"])
    return None


def write_watermark(day):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"last_date": day.isoformat()}))
    tmp.replace(STATE_FILE)


def run(start=None, end=None, names=None):
    key = api_key()
    mark = read_watermark()
    if start is None:
        if mark is None:
            raise SystemExit("Belum ada watermark. Jalankan backfill dengan --start.")
        start = mark - timedelta(days=LOOKBACK_DAYS - 1)
    end = end or date.today()
    regions = load_regions(names)
    log.info("Rentang %s s.d. %s | %d wilayah | watermark sebelum: %s",
             start, end, len(regions), mark)

    total, failed = 0, []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        jobs = {pool.submit(query_region, key, f, start, end): f for f in regions}
        for job in as_completed(jobs):
            props = jobs[job]["properties"]
            try:
                rows = job.result()
            except FetchError as err:
                log.error("%s gagal: %s", props["shapeName"], err)
                failed.append(props["shapeName"])
                continue
            # penulisan dilakukan di thread utama agar tidak berebut file
            merge_region(props["shapeID"], rows, start, end)
            total += len(rows)
            log.info("%s: %d baris agregat", props["shapeName"], len(rows))

    if failed:
        raise FetchError(f"{len(failed)} wilayah gagal, watermark tidak diubah")
    # watermark hanya maju untuk run seluruh wilayah yang berhasil dan tanpa celah
    if not names and (mark is None or (start <= mark + timedelta(days=1) and end > mark)):
        mark = end
        write_watermark(mark)
    log.info("Selesai: %d baris | watermark sesudah: %s", total, mark)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--regions", nargs="*", help="nama kabupaten/kota (untuk uji)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        run(args.start, args.end, args.regions)
    except FetchError as err:
        log.error("Ingestion gagal: %s", err)
        raise SystemExit(1) from err


if __name__ == "__main__":
    main()
