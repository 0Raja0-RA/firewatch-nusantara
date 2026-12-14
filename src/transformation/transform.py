"""Cleaning, standardisasi, dan spatial join ke kabupaten/kota.

Jalankan setelah validasi:  python -m src.transformation.transform

Keputusan cleaning:
- Hotspot tipe 1-3 (gunung api, sumber panas statis, lepas pantai) dibuang karena
  bukan kebakaran vegetasi. Kolom type hanya ada di data SP; data NRT dipertahankan.
- Titik di luar seluruh poligon kabupaten (negara tetangga atau laut) dibuang.
- Confidence rendah TIDAK dibuang, hanya diberi label agar bisa difilter saat analisis.
"""

import argparse
import json
import logging
from pathlib import Path

import duckdb

log = logging.getLogger("transformation")


def connect():
    con = duckdb.connect()
    con.execute("INSTALL spatial")
    con.execute("LOAD spatial")
    return con


def transform(data_dir=Path("data"), boundary_file=None):
    """Bangun ulang data/processed dari data/validated (idempotent)."""
    boundary_file = boundary_file or data_dir / "reference" / "idn_adm2.geojson"
    out = data_dir / "processed"
    out.mkdir(parents=True, exist_ok=True)
    con = connect()

    con.execute(
        "CREATE TABLE region AS SELECT shapeID AS region_id, shapeName AS region_name, geom "
        f"FROM ST_Read('{boundary_file}')"
    )
    con.execute(
        "CREATE TABLE firms AS SELECT *, row_number() OVER () AS rid "
        f"FROM read_parquet('{data_dir}/validated/firms.parquet')"
    )
    has_type = "type" in {r[0] for r in con.execute("DESCRIBE firms").fetchall()}
    fire_only = "coalesce(TRY_CAST(type AS INTEGER), 0) = 0" if has_type else "true"
    con.execute(f"CREATE TABLE fire AS SELECT * FROM firms WHERE {fire_only}")
    con.execute(
        "CREATE TABLE joined AS "
        "SELECT f.*, r.region_id, r.region_name FROM fire f "
        "JOIN region r ON ST_Contains(r.geom, ST_Point(f.longitude, f.latitude)) "
        # satu titik hanya boleh masuk satu wilayah (poligon bisa bersinggungan)
        "QUALIFY row_number() OVER (PARTITION BY f.rid ORDER BY r.region_id) = 1"
    )
    con.execute(
        "COPY (SELECT region_id, region_name, acq_date, "
        "acq_date + to_minutes((acq_time // 100) * 60 + acq_time % 100) AS acq_datetime_utc, "
        "latitude, longitude, satellite, "
        "CASE confidence WHEN 'l' THEN 'low' WHEN 'n' THEN 'nominal' ELSE 'high' END "
        "AS confidence, bright_ti4, frp, daynight, source FROM joined) "
        f"TO '{out}/hotspot.parquet' (FORMAT parquet)"
    )

    summary = {}
    total = con.execute("SELECT count(*) FROM firms").fetchone()[0]
    fire = con.execute("SELECT count(*) FROM fire").fetchone()[0]
    inside = con.execute("SELECT count(*) FROM joined").fetchone()[0]
    summary["hotspot"] = {
        "valid": total,
        "dibuang_bukan_kebakaran_vegetasi": total - fire,
        "dibuang_di_luar_wilayah": fire - inside,
        "hasil": inside,
        "confidence_low": con.execute(
            "SELECT count(*) FROM joined WHERE confidence = 'l'"
        ).fetchone()[0],
    }
    summary["top_kabupaten"] = con.execute(
        "SELECT region_name, count(*) FROM joined GROUP BY region_id, region_name "
        "ORDER BY 2 DESC LIMIT 10"
    ).fetchall()

    gfw = data_dir / "validated" / "gfw.parquet"
    if gfw.exists():
        con.execute(
            "COPY (SELECT g.region_id, r.region_name, g.alert_date, g.confidence, "
            "g.pixel_count, g.area_ha "
            f"FROM read_parquet('{gfw}') g JOIN region r USING (region_id)) "
            f"TO '{out}/forest_alert.parquet' (FORMAT parquet)"
        )
        summary["forest_alert"] = con.execute(
            f"SELECT count(*) FROM '{out}/forest_alert.parquet'"
        ).fetchone()[0]
    con.close()

    for key, value in summary["hotspot"].items():
        log.info("hotspot %-34s %8d", key, value)
    log.info("forest_alert: %s baris", summary.get("forest_alert", 0))
    log.info("10 kabupaten/kota dengan hotspot terbanyak:")
    for name, count in summary["top_kabupaten"]:
        log.info("  %-28s %6d", name, count)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    summary = transform(args.data_dir)
    state = args.data_dir / "state" / "transform_summary.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
