# Arsitektur Firewatch Nusantara

> Dokumen ini menggambarkan implementasi per 14 Desember 2026.

## Tujuan

Menggabungkan data hotspot satelit dan alert gangguan tutupan pohon menjadi tabel analitik per kabupaten/kota, lalu menghasilkan perkiraan dan deteksi lonjakan hotspot mingguan.

## Arsitektur Sistem

```mermaid
flowchart LR
    subgraph SRC["Sumber data"]
        FIRMS["NASA FIRMS<br/>hotspot VIIRS NOAA-20"]
        GFW["Global Forest Watch<br/>integrated alerts"]
        GEO["geoBoundaries<br/>ADM2"]
    end

    subgraph DOCKER["Docker Compose"]
        subgraph AF["Apache Airflow (jadwal harian)"]
            ING["Ingestion"] --> VAL["Validasi"] --> TRF["Transformasi<br/>dan spatial join"] --> LOAD["Load"] --> CHK["Cek warehouse"]
        end
        RAW[("Raw<br/>Parquet")]
        QUA[("Quarantine<br/>Parquet")]
        DWH[("DuckDB<br/>star schema")]
        PG[("PostgreSQL<br/>metadata Airflow")]
    end

    FIRMS --> ING
    GFW --> ING
    GEO --> ING
    ING --> RAW
    VAL --> QUA
    LOAD --> DWH
    ANL["Analitik<br/>(dijalankan terpisah)"] --> OUT["Laporan, grafik,<br/>daftar kabupaten anomali"]
    DWH --> ANL
    AF -.-> PG
    AF -.-> ALERT["Log dan webhook<br/>kegagalan"]

    GH["GitHub Actions<br/>lint, test, deploy-check"] -.-> DOCKER
```

## Data Flow

```mermaid
flowchart TD
    A["API FIRMS dan GFW"] -->|"incremental: watermark + lookback"| B["data/raw<br/>Parquet per sumber dan tanggal"]
    B --> C{"Sesuai data contract?"}
    C -->|"tidak"| Q["data/quarantine<br/>baris + alasan penolakan"]
    C -->|"ya"| D["data/validated"]
    D --> E["Spatial join ke kabupaten<br/>dan deduplikasi"]
    G["geoBoundaries ADM2"] --> E
    E --> F["DuckDB<br/>fact_hotspot, fact_forest_alert,<br/>dim_region, dim_date"]
    F --> H["Fitur mingguan per kabupaten"]
    H --> I["Forecasting dan anomaly detection"]
```

## Komponen

| Komponen | Teknologi | Fungsi |
|---|---|---|
| Ingestion | Python (`src/ingestion`) | Mengambil data dengan jendela tanggal, timeout, retry/backoff, dan watermark |
| Raw storage | Parquet | Menyimpan data mentah agar pipeline bisa diproses ulang tanpa memanggil API lagi |
| Validasi | Python (`src/validation`) | Memeriksa data contract dan memisahkan data tidak valid ke quarantine |
| Transformasi | DuckDB spatial (`src/transformation`) | Spatial join, deduplikasi, standardisasi, agregasi |
| Warehouse | DuckDB | Star schema untuk analisis |
| Analitik | Python (`src/analytics`) | Perkiraan hotspot mingguan dan deteksi anomali |
| Orkestrasi | Apache Airflow, LocalExecutor | Dependensi task, jadwal harian, retry |
| Monitoring | Metrik run (JSONL), log, webhook | Jumlah baris, data dikarantina, durasi, kegagalan |
| CI | GitHub Actions | Lint, unit test, DAG test, dan deploy-check pada setiap push |

## Keputusan Desain

| Keputusan | Alasan |
|---|---|
| Batch harian, bukan streaming | Data satelit datang per lintasan dan alert GFW diperbarui harian, sehingga streaming tidak memberi manfaat tambahan |
| DuckDB | Cukup untuk volume ini, mendukung spatial join, dan tidak perlu server database terpisah |
| LocalExecutor | Berjalan di satu laptop dengan RAM WSL dibatasi 8 GB |
| Satu satelit (NOAA-20) | Deret waktu konsisten: arsip SP sampai 31 Agustus 2026, NRT sesudahnya |
| Alert GFW diambil sebagai agregat | Data per piksel terlalu besar (544 ribu piksel untuk satu kabupaten dalam satu bulan). Grain yang disimpan: kabupaten, tanggal, confidence |
| Satu penulis DuckDB | DuckDB hanya mengizinkan satu proses penulis: build_warehouse berjalan tunggal dan DAG dibatasi max_active_runs=1 |

## Idempotency dan Data Terlambat

- File raw ditulis per sumber dan tanggal; menjalankan ulang menimpa partisi yang sama.
- Lapisan validated, processed, dan warehouse dibangun ulang seluruhnya dari raw, sehingga tidak ada baris ganda.
- Duplikat (koordinat, tanggal, jam, satelit) dipindahkan ke quarantine.
- Data SP menggantikan data NRT bila tanggal tersebut diambil ulang setelah SP tersedia.
- Setiap run mengambil ulang beberapa hari sebelum watermark (lookback), karena data dapat terlambat atau direvisi.
- Watermark tiap sumber hanya maju bila ingestion sumber tersebut berhasil.

## Pencegahan Data Leakage

Alert GFW dapat mencakup gangguan akibat kebakaran itu sendiri. Fitur alert untuk memperkirakan hotspot pada suatu minggu hanya boleh memakai alert **sebelum** minggu tersebut.

## Alternatif yang Dipertimbangkan

| Alternatif | Alasan tidak dipilih |
|---|---|
| Kafka (streaming) | Menambah beban operasional tanpa kebutuhan real-time |
| PostgreSQL + PostGIS sebagai warehouse | Perlu server dan memori tambahan; dapat dipertimbangkan bila butuh banyak penulis |
| Dagster atau Prefect | Airflow sudah dipakai selama praktikum |
| CeleryExecutor | Terlalu berat untuk satu mesin |
