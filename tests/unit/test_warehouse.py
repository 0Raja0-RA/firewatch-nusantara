import json

import duckdb

from src.modeling.build_warehouse import build


def test_star_schema_dibangun_dan_aman_diulang(tmp_path):
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "idn_adm2.geojson").write_text(json.dumps({"features": [
        {"properties": {"shapeID": "A", "shapeName": "Uji"}},
        {"properties": {"shapeID": "B", "shapeName": "Kosong"}},
    ]}))
    (tmp_path / "processed").mkdir()
    duckdb.execute(
        "COPY (SELECT 'A' AS region_id, DATE '2026-08-23' AS acq_date, "
        "TIMESTAMP '2026-08-23 06:00' AS acq_datetime_utc, -1.5 AS latitude, "
        "110.5 AS longitude, 'N20' AS satellite, 'high' AS confidence, "
        "330.0 AS bright_ti4, 4.0 AS frp, 'D' AS daynight, 'uji' AS source "
        f"FROM range(2)) TO '{tmp_path}/processed/hotspot.parquet' (FORMAT parquet)"
    )
    duckdb.execute(
        "COPY (SELECT 'A' AS region_id, '2026-08-21' AS alert_date, 'high' AS confidence, "
        "10 AS pixel_count, 1.5 AS area_ha) "
        f"TO '{tmp_path}/processed/forest_alert.parquet' (FORMAT parquet)"
    )
    first = build(tmp_path)
    assert first == build(tmp_path)
    assert first == {"dim_date": 3, "dim_region": 2, "fact_hotspot": 2, "fact_forest_alert": 1}
    con = duckdb.connect(str(tmp_path / "warehouse" / "firewatch.duckdb"), read_only=True)
    # dua hotspot dan satu alert pada minggu yang sama tidak boleh saling melipatgandakan
    assert con.execute(
        "SELECT hotspot_count, alert_area_ha FROM v_weekly_region"
    ).fetchall() == [(2, 1.5)]
