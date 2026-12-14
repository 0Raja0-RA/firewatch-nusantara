"""Simulasi data rusak untuk memperlihatkan quarantine.

Menyalin beberapa baris raw asli ke data/demo, merusaknya dengan sengaja, lalu
memvalidasinya. Data asli di data/raw tidak diubah.

Jalankan:  python -m scripts.demo_quarantine
"""

import logging
import shutil
from pathlib import Path

import duckdb

from src.validation.validate import validate

DEMO = Path("data/demo")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    shutil.rmtree(DEMO, ignore_errors=True)
    (DEMO / "raw" / "firms").mkdir(parents=True)
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE t AS SELECT * FROM read_parquet('data/raw/firms/**/*.parquet', "
        "union_by_name=true, hive_partitioning=false) LIMIT 5"
    )
    con.execute("CREATE TABLE d AS SELECT * FROM t")
    # acq_time diubah agar tiap baris rusak punya kunci unik (tidak tercatat duplikat)
    broken = [("latitude", "45.0"), ("confidence", "x"), ("frp", "-3")]
    for minute, (column, value) in enumerate(broken, 1):
        con.execute(
            f"INSERT INTO d SELECT * REPLACE ('{value}' AS {column}, "
            f"'000{minute}' AS acq_time) FROM t LIMIT 1"
        )
    con.execute("INSERT INTO d SELECT * FROM t OFFSET 1 LIMIT 1")  # duplikat
    con.execute(f"COPY d TO '{DEMO}/raw/firms/demo.parquet' (FORMAT parquet)")

    validate("firms", DEMO)
    print("\nIsi quarantine (simulasi):")
    duckdb.sql(
        f"SELECT latitude, longitude, confidence, frp, reject_reason "
        f"FROM '{DEMO}/quarantine/firms.parquet'"
    ).show(max_width=160)


if __name__ == "__main__":
    main()
