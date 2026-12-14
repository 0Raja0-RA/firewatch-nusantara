"""Data contract sumber data.

Setiap aturan = (kolom, tipe, wajib, keterangan, kondisi SQL yang harus benar).
Kolom raw bertipe teks, sehingga tipe diperiksa dengan TRY_CAST.
"""

FIRMS = {
    "key": ["satellite", "latitude", "longitude", "acq_date", "acq_time"],
    "rules": [
        ("latitude", "DOUBLE", True, "-11 s.d. 6 (Indonesia)",
         "TRY_CAST(latitude AS DOUBLE) BETWEEN -11 AND 6"),
        ("longitude", "DOUBLE", True, "95 s.d. 141 (Indonesia)",
         "TRY_CAST(longitude AS DOUBLE) BETWEEN 95 AND 141"),
        ("acq_date", "DATE", True, "tanggal valid, tidak di masa depan",
         "TRY_CAST(acq_date AS DATE) <= current_date"),
        ("acq_time", "INTEGER", True, "0 s.d. 2359 (UTC)",
         "TRY_CAST(acq_time AS INTEGER) BETWEEN 0 AND 2359"),
        ("satellite", "VARCHAR", True, "tidak kosong", "satellite <> ''"),
        ("confidence", "VARCHAR", True, "l, n, atau h", "confidence IN ('l', 'n', 'h')"),
        ("bright_ti4", "DOUBLE", True, "200 s.d. 500 K",
         "TRY_CAST(bright_ti4 AS DOUBLE) BETWEEN 200 AND 500"),
        ("frp", "DOUBLE", True, "0 atau lebih (MW)", "TRY_CAST(frp AS DOUBLE) >= 0"),
        ("daynight", "VARCHAR", True, "D atau N", "daynight IN ('D', 'N')"),
    ],
}

GFW = {
    "key": ["region_id", "alert_date", "confidence"],
    "rules": [
        ("region_id", "VARCHAR", True, "tidak kosong", "region_id <> ''"),
        ("alert_date", "DATE", True, "tanggal valid, tidak di masa depan",
         "TRY_CAST(alert_date AS DATE) <= current_date"),
        ("confidence", "VARCHAR", True, "nominal, high, atau highest",
         "confidence IN ('nominal', 'high', 'highest')"),
        ("pixel_count", "BIGINT", True, "lebih dari 0", "TRY_CAST(pixel_count AS BIGINT) > 0"),
        ("area_ha", "DOUBLE", True, "lebih dari 0", "TRY_CAST(area_ha AS DOUBLE) > 0"),
    ],
}

CONTRACTS = {"firms": FIRMS, "gfw": GFW}
