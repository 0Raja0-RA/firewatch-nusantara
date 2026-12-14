"""Ingestion hotspot NASA FIRMS (VIIRS NOAA-20) ke Parquet.

Contoh:
  python -m src.ingestion.firms --start 2026-08-23 --end 2026-08-29   # backfill
  python -m src.ingestion.firms                                       # incremental
"""

import argparse
import csv
import io
import json
import logging
import os
import tempfile
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb

from src.ingestion.http_client import FetchError, fetch

log = logging.getLogger("ingestion.firms")

BASE_URL = os.getenv("FIRMS_BASE_URL", "https://firms.modaps.eosdis.nasa.gov/api")
BBOX = "95,-11,141,6"  # Indonesia: barat, selatan, timur, utara
SP, NRT = "VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT"
WINDOW_DAYS = 5  # batas API per request
LOOKBACK_DAYS = 3  # ambil ulang hari terakhir karena data bisa terlambat
RAW_DIR = Path("data/raw/firms")
STATE_FILE = Path("data/state/firms_watermark.json")


def api_key():
    key = os.getenv("FIRMS_MAP_KEY")
    if not key and Path(".env").exists():
        for line in Path(".env").read_text().splitlines():
            if line.startswith("FIRMS_MAP_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        raise SystemExit("FIRMS_MAP_KEY belum diset")
    return key


def availability(key):
    """Kembalikan {data_id: (tanggal_awal, tanggal_akhir)}."""
    body = fetch(f"{BASE_URL}/data_availability/csv/{key}/ALL").decode()
    return {
        r["data_id"]: (date.fromisoformat(r["min_date"]), date.fromisoformat(r["max_date"]))
        for r in csv.DictReader(io.StringIO(body))
    }


def windows(start, end, sp_end):
    """Pecah rentang tanggal menjadi (source, tanggal_awal, jumlah_hari)."""
    while start <= end:
        source = SP if start <= sp_end else NRT
        last = min(end, start + timedelta(days=WINDOW_DAYS - 1))
        if source == SP:
            last = min(last, sp_end)  # SP dan NRT tidak dicampur dalam satu jendela
        yield source, start, (last - start).days + 1
        start = last + timedelta(days=1)


def read_watermark():
    if STATE_FILE.exists():
        return date.fromisoformat(json.loads(STATE_FILE.read_text())["last_date"])
    return None


def write_watermark(day):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"last_date": day.isoformat()}))
    tmp.replace(STATE_FILE)


def write_partition(day, rows):
    """Tulis satu file per tanggal; run ulang menimpa file yang sama (idempotent)."""
    target = RAW_DIR / f"acq_date={day}" / "hotspot.parquet"
    if not rows:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".csv", newline="", delete=False) as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    tmp = target.with_suffix(".tmp")
    try:
        # raw disimpan apa adanya sebagai teks; tipe data ditangani di tahap validasi
        duckdb.execute(
            f"COPY (SELECT * FROM read_csv('{fh.name}', header=true, all_varchar=true)) "
            f"TO '{tmp}' (FORMAT parquet)"
        )
        tmp.replace(target)
    finally:
        os.unlink(fh.name)


def ingest_window(key, source, start, days):
    text = fetch(f"{BASE_URL}/area/csv/{key}/{source}/{BBOX}/{days}/{start}").decode()
    if not text.startswith("latitude"):
        raise FetchError(f"Respons FIRMS tidak terduga: {text[:200]}")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    by_day = defaultdict(list)
    for row in csv.DictReader(io.StringIO(text)):
        row.update(source=source, ingested_at=stamp)
        by_day[row["acq_date"]].append(row)
    total = 0
    for offset in range(days):
        day = start + timedelta(days=offset)
        rows = by_day.get(day.isoformat(), [])
        write_partition(day, rows)
        total += len(rows)
    log.info("%s %s (%d hari): %d baris", source, start, days, total)
    return total


def run(start=None, end=None):
    key = api_key()
    avail = availability(key)
    sp_end, latest = avail[SP][1], max(avail[SP][1], avail[NRT][1])
    mark = read_watermark()
    if start is None:
        if mark is None:
            raise SystemExit("Belum ada watermark. Jalankan backfill dengan --start.")
        start = mark - timedelta(days=LOOKBACK_DAYS - 1)
    end = min(end or latest, latest)
    log.info("Rentang %s s.d. %s | watermark sebelum: %s", start, end, mark)

    total = 0
    for source, first, days in windows(start, end, sp_end):
        total += ingest_window(key, source, first, days)
        last = first + timedelta(days=days - 1)
        # watermark hanya maju bila tersambung dengan data yang sudah ada (tanpa celah)
        if mark is None or (first <= mark + timedelta(days=1) and last > mark):
            mark = last
            write_watermark(mark)
        time.sleep(0.5)  # jeda sopan terhadap rate limit (5000 transaksi / 10 menit)
    log.info("Selesai: %d baris | watermark sesudah: %s", total, mark)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        run(args.start, args.end)
    except FetchError as err:
        log.error("Ingestion gagal: %s", err)
        raise SystemExit(1) from err


if __name__ == "__main__":
    main()
