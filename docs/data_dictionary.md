# Data Dictionary: Star Schema

Database: `data/warehouse/firewatch.duckdb`. Definisi tabel ada di [`sql/star_schema.sql`](../sql/star_schema.sql).

```mermaid
erDiagram
    dim_date ||--o{ fact_hotspot : date_key
    dim_region ||--o{ fact_hotspot : region_key
    dim_date ||--o{ fact_forest_alert : date_key
    dim_region ||--o{ fact_forest_alert : region_key

    dim_date {
        int date_key PK
        date full_date
        int year
        int month
        int day
        int iso_week
        date week_start
    }
    dim_region {
        int region_key PK
        string region_id UK
        string region_name
    }
    fact_hotspot {
        bigint hotspot_id PK
        int date_key FK
        int region_key FK
        timestamp acq_datetime_utc
        double latitude
        double longitude
        string satellite
        string confidence
        double brightness_k
        double frp_mw
        string daynight
        string source
    }
    fact_forest_alert {
        int date_key PK, FK
        int region_key PK, FK
        string confidence PK
        bigint pixel_count
        double area_ha
    }
```

| Tabel | Grain | Catatan |
|---|---|---|
| `dim_date` | Satu hari | Kunci `YYYYMMDD` |
| `dim_region` | Satu kabupaten/kota | Seluruh poligon ADM2, termasuk yang tidak punya kejadian |
| `fact_hotspot` | Satu deteksi hotspot | Waktu dalam UTC |
| `fact_forest_alert` | Wilayah, tanggal, confidence | Agregat piksel dan luas |

View `v_weekly_region` meringkas kedua fakta per wilayah per minggu untuk analitik.
