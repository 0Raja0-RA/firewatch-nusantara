import json

import duckdb

from src.transformation.transform import transform


def test_spatial_join_dan_cleaning(tmp_path):
    ring = [[110, -2], [111, -2], [111, -1], [110, -1], [110, -2]]
    boundary = tmp_path / "adm2.geojson"
    boundary.write_text(json.dumps({"type": "FeatureCollection", "features": [{
        "type": "Feature",
        "properties": {"shapeID": "A", "shapeName": "Uji"},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }]}))
    (tmp_path / "validated").mkdir()
    # titik: di dalam (vegetasi), di dalam (gunung api), di luar wilayah
    duckdb.execute(
        "COPY (SELECT lat::DOUBLE AS latitude, 110.5::DOUBLE AS longitude, "
        "DATE '2026-08-23' AS acq_date, 615 AS acq_time, 'N20' AS satellite, "
        "'n' AS confidence, 330.0 AS bright_ti4, 4.0 AS frp, 'D' AS daynight, "
        "'uji' AS source, type FROM (VALUES (-1.5, '0'), (-1.4, '1'), (5.0, '0')) "
        f"v(lat, type)) TO '{tmp_path}/validated/firms.parquet' (FORMAT parquet)"
    )
    result = transform(tmp_path, boundary)["hotspot"]
    assert result["dibuang_bukan_kebakaran_vegetasi"] == 1
    assert result["dibuang_di_luar_wilayah"] == 1
    assert result["hasil"] == 1
    hour = duckdb.sql(
        f"SELECT hour(acq_datetime_utc), region_name FROM '{tmp_path}/processed/hotspot.parquet'"
    ).fetchall()
    assert hour == [(6, "Uji")]
