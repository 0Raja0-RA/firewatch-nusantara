# Data lineage

```mermaid
flowchart LR
  F[NASA FIRMS API] -->|ingest_firms| RF[raw/firms<br>acq_date=YYYY-MM-DD]
  G[GFW Data API] -->|ingest_gfw| RG[raw/gfw<br>region_id=ID]
  B[geoBoundaries ADM2] --> REF[reference/idn_adm2.geojson]
  RF -->|validate| V[validated]
  RG -->|validate| V
  RF -->|data tidak valid| Q[quarantine]
  RG -->|data tidak valid| Q
  V -->|transform| P[processed]
  REF -->|spatial join| P
  P -->|build_warehouse| W[fact_hotspot, fact_forest_alert<br>dim_date, dim_region]
  REF --> W
  W --> A[v_weekly_region]
```

| Lapisan | Perubahan dari lapisan sebelumnya |
|---|---|
| raw | Apa adanya dari API, ditambah `source` dan `ingested_at` (FIRMS) |
| validated | Tipe data diterapkan; baris yang melanggar kontrak dipindah ke quarantine |
| processed | Hotspot non-vegetasi dan di luar wilayah dibuang, diberi `region_id` |
| warehouse | Diberi surrogate key `date_key` dan `region_key` |
| v_weekly_region | Agregasi per kabupaten per minggu |

## Menelusuri satu angka

```bash
python -m scripts.trace_lineage --region Ketapang --week 2026-08-24
```

Script menghitung ulang angka tersebut di setiap lapisan lalu menampilkan satu baris asli
beserta file raw, sumber (SP/NRT), dan waktu pengambilannya.
