"""Validasi data raw: data valid ke data/validated, sisanya ke data/quarantine.

Jalankan:  python -m src.validation.validate
"""

import argparse
import json
import logging
from pathlib import Path

import duckdb

from src.validation.contracts import CONTRACTS

log = logging.getLogger("validation")


def validate(source, data_dir=Path("data")):
    """Kembalikan ringkasan {total, valid, quarantine, alasan}. Aman dijalankan ulang."""
    contract = CONTRACTS[source]
    pattern = str(data_dir / "raw" / source / "**" / "*.parquet")
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE raw AS SELECT * FROM "
        f"read_parquet('{pattern}', union_by_name=true, hive_partitioning=false)"
    )
    columns = {row[0] for row in con.execute("DESCRIBE raw").fetchall()}
    missing = [r[0] for r in contract["rules"] if r[2] and r[0] not in columns]
    if missing:  # perubahan skema: hentikan pipeline, jangan diam-diam karantina semua
        raise ValueError(f"{source}: kolom wajib hilang: {missing}")

    checks = [
        f"CASE WHEN NOT coalesce({condition}, false) THEN '{column}: {note}' END"
        for column, _, _, note, condition in contract["rules"]
    ]
    key = ", ".join(contract["key"])
    checks.append("CASE WHEN _urutan > 1 THEN 'duplikat' END")
    con.execute(
        f"CREATE TABLE checked AS SELECT *, concat_ws('; ', {', '.join(checks)}) AS reject_reason "
        f"FROM (SELECT *, row_number() OVER (PARTITION BY {key}) AS _urutan FROM raw)"
    )

    casts = ", ".join(
        f"CAST({column} AS {dtype}) AS {column}"
        for column, dtype, *_ in contract["rules"]
        if dtype != "VARCHAR"
    )
    outputs = {
        "validated": f"SELECT * EXCLUDE (_urutan, reject_reason) REPLACE ({casts}) "
                     "FROM checked WHERE reject_reason = ''",
        "quarantine": "SELECT * EXCLUDE (_urutan) FROM checked WHERE reject_reason <> ''",
    }
    for folder, query in outputs.items():
        target = data_dir / folder / f"{source}.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        con.execute(f"COPY ({query}) TO '{target}' (FORMAT parquet)")

    total = con.execute("SELECT count(*) FROM checked").fetchone()[0]
    rejected = con.execute("SELECT count(*) FROM checked WHERE reject_reason <> ''").fetchone()[0]
    reasons = dict(
        con.execute(
            "SELECT reject_reason, count(*) FROM checked WHERE reject_reason <> '' "
            "GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall()
    )
    con.close()
    summary = {"total": total, "valid": total - rejected,
               "quarantine": rejected, "alasan": reasons}
    log.info("%s: total %d | valid %d | quarantine %d",
             source, total, total - rejected, rejected)
    for reason, count in reasons.items():
        log.info("  %6d  %s", count, reason)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    summary = {source: validate(source, args.data_dir) for source in CONTRACTS}
    state = args.data_dir / "state" / "quality_summary.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
