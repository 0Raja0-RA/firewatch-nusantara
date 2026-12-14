"""Bangun star schema DuckDB dari data/processed.

Jalankan:  python -m src.modeling.build_warehouse

Database dibangun di file sementara lalu menggantikan file lama sekaligus, sehingga
aman dijalankan ulang dan database lama tetap utuh bila proses gagal.
"""

import argparse
import json
import logging
from pathlib import Path

import duckdb

log = logging.getLogger("modeling")

SCHEMA_SQL = Path(__file__).resolve().parents[2] / "sql" / "star_schema.sql"
TABLES = ["dim_date", "dim_region", "fact_hotspot", "fact_forest_alert"]


def build(data_dir=Path("data")):
    """Kembalikan jumlah baris tiap tabel."""
    target = data_dir / "warehouse" / "firewatch.duckdb"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".building")
    tmp.unlink(missing_ok=True)

    features = json.loads((data_dir / "reference" / "idn_adm2.geojson").read_text())["features"]
    con = duckdb.connect(str(tmp))
    con.execute("CREATE TEMP TABLE src_region (region_id VARCHAR, region_name VARCHAR)")
    con.executemany(
        "INSERT INTO src_region VALUES (?, ?)",
        [(f["properties"]["shapeID"], f["properties"]["shapeName"]) for f in features],
    )
    processed = data_dir / "processed"
    for view, name in [("src_hotspot", "hotspot"), ("src_alert", "forest_alert")]:
        con.execute(
            f"CREATE TEMP VIEW {view} AS SELECT * REPLACE "
            f"({'CAST(acq_date AS DATE) AS acq_date' if name == 'hotspot' else 'CAST(alert_date AS DATE) AS alert_date'}) "
            f"FROM read_parquet('{processed / name}.parquet')"
        )
    con.execute(SCHEMA_SQL.read_text())

    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
    # tidak boleh ada baris fakta yang hilang saat join ke dimensi
    for view, table in [("src_hotspot", "fact_hotspot"), ("src_alert", "fact_forest_alert")]:
        expected = con.execute(f"SELECT count(*) FROM {view}").fetchone()[0]
        if counts[table] != expected:
            raise ValueError(f"{table}: {counts[table]} baris, seharusnya {expected}")
    con.close()
    tmp.replace(target)
    for table, count in counts.items():
        log.info("%-18s %8d baris", table, count)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    build(args.data_dir)


if __name__ == "__main__":
    main()
