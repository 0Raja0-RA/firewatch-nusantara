"""Telusuri satu angka di warehouse sampai ke file raw.

Contoh:  python -m scripts.trace_lineage --region Ketapang --week 2026-08-24
"""

import argparse
from datetime import date
from pathlib import Path

import duckdb

DATA = Path("data")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", default="Ketapang")
    parser.add_argument("--week", type=date.fromisoformat, default=date(2026, 8, 24),
                        help="tanggal Senin awal minggu")
    args = parser.parse_args()

    con = duckdb.connect(str(DATA / "warehouse" / "firewatch.duckdb"), read_only=True)

    def one(sql, *p):
        return con.execute(sql, list(p)).fetchone()


    row = one("SELECT hotspot_count, region_key FROM v_weekly_region "
              "WHERE region_name = ? AND week_start = ?", args.region, args.week)
    if not row:
        raise SystemExit("Tidak ada data untuk wilayah/minggu tersebut")
    total, region_key = row
    print(f"ANGKA YANG DITELUSURI: {total} hotspot di {args.region}, minggu {args.week}\n")

    con.execute(
        "CREATE TEMP TABLE jejak AS SELECT f.* FROM fact_hotspot f "
        "JOIN dim_date d USING (date_key) WHERE region_key = ? AND week_start = ?",
        [region_key, args.week],
    )
    fact = one("SELECT count(*) FROM jejak")[0]

    # kunci satu deteksi: waktu dan koordinat
    waktu = ("CAST(acq_date AS DATE) + to_minutes((CAST(acq_time AS INTEGER) // 100) * 60 "
             "+ CAST(acq_time AS INTEGER) % 100)")

    def matched(source):
        return one(
            "SELECT count(*) FROM jejak j SEMI JOIN "
            f"(SELECT {waktu} AS t, CAST(latitude AS DOUBLE) AS lat, "
            f"CAST(longitude AS DOUBLE) AS lon FROM {source}) s "
            "ON s.t = j.acq_datetime_utc AND s.lat = j.latitude AND s.lon = j.longitude"
        )[0]

    processed = one(
        "SELECT count(*) FROM jejak j SEMI JOIN read_parquet(?) p "
        "USING (acq_datetime_utc, latitude, longitude)",
        str(DATA / "processed" / "hotspot.parquet"),
    )[0]
    raw = (f"read_parquet('{DATA}/raw/firms/**/*.parquet', union_by_name=true, "
           "hive_partitioning=false, filename=true)")

    layers = [
        ("1. v_weekly_region (analitik)", total),
        ("2. fact_hotspot (warehouse)", fact),
        ("3. data/processed", processed),
        ("4. data/validated", matched(f"read_parquet('{DATA}/validated/firms.parquet')")),
        ("5. data/raw", matched(raw)),
    ]
    for name, count in layers:
        print(f"  {name:<32} {count:>7}")
    print("  Semua lapisan cocok" if len({c for _, c in layers}) == 1
          else "  PERINGATAN: jumlah antar lapisan berbeda")

    lat, lon, t = one("SELECT latitude, longitude, acq_datetime_utc FROM jejak "
                      "ORDER BY frp_mw DESC, acq_datetime_utc LIMIT 1")
    sample = one(
        "SELECT filename, source, ingested_at, latitude, longitude, acq_date, acq_time, "
        f"confidence, frp FROM {raw} WHERE CAST(latitude AS DOUBLE) = ? "
        f"AND CAST(longitude AS DOUBLE) = ? AND {waktu} = ?", lat, lon, t)
    print("\nCONTOH SATU BARIS (FRP tertinggi) di file raw:")
    for name, value in zip(
        ["file", "source", "ingested_at", "latitude", "longitude",
         "acq_date", "acq_time", "confidence", "frp"], sample):
        print(f"  {name:<12} {value}")


if __name__ == "__main__":
    main()
