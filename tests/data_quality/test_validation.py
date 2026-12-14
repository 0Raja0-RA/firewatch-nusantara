"""Test aturan data contract. Baris di sini data uji buatan, bukan dataset proyek."""

import duckdb
import pytest

from src.validation.validate import validate

GOOD = {
    "latitude": "-1.5", "longitude": "110.2", "acq_date": "2026-08-23",
    "acq_time": "600", "satellite": "N20", "confidence": "n",
    "bright_ti4": "330.1", "frp": "4.2", "daynight": "D",
}


def write_raw(tmp_path, rows):
    folder = tmp_path / "raw" / "firms"
    folder.mkdir(parents=True, exist_ok=True)
    columns = list(rows[0])
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({', '.join(c + ' VARCHAR' for c in columns)})")
    con.executemany(
        f"INSERT INTO t VALUES ({', '.join('?' * len(columns))})",
        [[row[c] for c in columns] for row in rows],
    )
    con.execute(f"COPY t TO '{folder}/test.parquet' (FORMAT parquet)")


@pytest.mark.parametrize(
    "column, value",
    [
        ("latitude", "45"), ("longitude", "10"), ("acq_date", "bukan-tanggal"),
        ("acq_time", "2500"), ("confidence", "x"), ("frp", "-1"),
        ("daynight", None),
    ],
)
def test_baris_tidak_valid_dikarantina_dengan_alasan(tmp_path, column, value):
    write_raw(tmp_path, [GOOD, {**GOOD, "acq_time": "700", column: value}])
    summary = validate("firms", tmp_path)
    assert (summary["valid"], summary["quarantine"]) == (1, 1)
    assert next(iter(summary["alasan"])).startswith(column)


def test_duplikat_dikarantina_dan_run_ulang_konsisten(tmp_path):
    write_raw(tmp_path, [GOOD, GOOD])
    first = validate("firms", tmp_path)
    assert first == validate("firms", tmp_path)
    assert (first["valid"], first["quarantine"]) == (1, 1)


def test_kolom_wajib_hilang_menghentikan_pipeline(tmp_path):
    write_raw(tmp_path, [{k: v for k, v in GOOD.items() if k != "frp"}])
    with pytest.raises(ValueError, match="frp"):
        validate("firms", tmp_path)
