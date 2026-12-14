<div align="center">

# Firewatch Nusantara

**Pipeline data end-to-end untuk memantau risiko kebakaran hutan dan lahan per kabupaten/kota di Indonesia**

Hotspot satelit NASA FIRMS dan alert deforestasi Global Forest Watch diolah menjadi star schema, prediksi mingguan, dan daftar kabupaten dengan lonjakan tidak wajar.

[![CI](https://github.com/0Raja0-RA/firewatch-nusantara/actions/workflows/ci.yml/badge.svg)](https://github.com/0Raja0-RA/firewatch-nusantara/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache%20Airflow-2.10.5-017CEE?logo=apacheairflow&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-star%20schema-FFF000?logo=duckdb&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-forecasting-F7931E?logo=scikitlearn&logoColor=white)
![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)

<img src="docs/analytics/01_tren_mingguan.png" alt="Tren hotspot mingguan 2023-2026" width="90%">

</div>

---

## Daftar Isi

- [Gambaran Umum](#gambaran-umum)
- [Arsitektur](#arsitektur)
- [Hasil Analisis](#hasil-analisis)
- [Menjalankan Secara Lokal](#menjalankan-secara-lokal)
- [Demonstrasi](#demonstrasi)
- [Struktur Proyek](#struktur-proyek)
- [Keterbatasan](#keterbatasan)
- [Sumber Data dan Lisensi](#sumber-data-dan-lisensi)

---

## Gambaran Umum

Pertanyaan yang dijawab:

1. Apakah alert pembukaan hutan diikuti kenaikan hotspot di kabupaten yang sama?
2. Kabupaten mana yang mengalami lonjakan hotspot tidak wajar dibanding riwayatnya?
3. Berapa perkiraan jumlah hotspot minggu berikutnya per kabupaten?

| | |
|---|---|
| **Periode data** | 1 Januari 2023 sampai 14 Desember 2026 |
| **Volume** | 1,22 juta baris FIRMS mentah, 1,08 juta hotspot bersih, 282 ribu baris alert |
| **Cakupan** | 519 kabupaten/kota |
| **Orkestrasi** | Airflow, 6 task, jadwal harian 06.00 WIB dan manual |
| **Pengujian** | Unit test, data quality test, DAG test, lint |

---

## Arsitektur

```mermaid
flowchart LR
    F[NASA FIRMS] --> I1[ingest_firms]
    G[GFW Data API] --> I2[ingest_gfw]
    I1 --> R[(raw<br>Parquet)]
    I2 --> R
    R --> V[validate]
    V -->|tidak valid| Q[(quarantine)]
    V --> T[transform<br>spatial join]
    B[geoBoundaries] --> T
    T --> W[build_warehouse]
    W --> D[(DuckDB<br>star schema)]
    D --> C[check_warehouse]
    D --> A[analitik<br>EDA, forecasting, anomali]
```

Task Airflow berjalan sampai `check_warehouse`. Analitik dijalankan terpisah dengan `python -m src.analytics.run`. Penjelasan lengkap: [arsitektur](docs/architecture.md), [data dictionary](docs/data_dictionary.md), [data lineage](docs/lineage.md).

| Aspek | Implementasi |
|---|---|
| Ingestion | Jendela 5 hari, timeout, retry dengan backoff 2/4/8 detik, watermark dan lookback |
| Idempotency | File raw ditimpa per partisi; lapisan berikutnya dibangun ulang seluruhnya |
| Data quality | Data contract, quarantine beserta alasan, quality gate di akhir DAG |
| Monitoring | Metrik tiap run, `pipeline_health`, alert Discord atau Slack |
| CI/CD | GitHub Actions: lint, test, DAG test, lalu deploy-check |

---

## Hasil Analisis

- **2026 jauh di atas tahun sebelumnya**: 661.917 hotspot, dibanding 233.545 (2023), 100.442 (2024), dan 81.454 (2025).
- **Risiko terkonsentrasi**: 10 kabupaten/kota menyumbang 36% hotspot.
- **Alert deforestasi adalah sinyal lemah**: setelah pola musim dibuang, korelasi tertinggi hanya 0,26 pada minggu yang sama.

<table>
<tr>
<td width="50%"><img src="docs/analytics/02_top_kabupaten.png" alt="Kabupaten teratas"></td>
<td width="50%"><img src="docs/analytics/03_korelasi_lag.png" alt="Korelasi lag"></td>
</tr>
<tr>
<td width="50%"><img src="docs/analytics/05_anomali.png" alt="Anomali"></td>
<td width="50%"><img src="docs/analytics/04_forecast_vs_aktual.png" alt="Forecast"></td>
</tr>
</table>

### Evaluasi forecasting

Model dipilih dari tahun validasi 2025; 2026 hanya untuk pengujian.

| Model | MAE 2025 | MAE 2026 |
|---|---:|---:|
| Baseline: sama dengan minggu lalu | 3,30 | **15,06** |
| Baseline: rata-rata musiman | 5,39 | 22,02 |
| Gradient boosting, skala log (terpilih) | **2,46** | 22,04 |
| Gradient boosting, selisih minggu lalu | 2,63 | 17,82 |

Model unggul sekitar 25% pada tahun normal, tetapi kalah pada 2026 karena jumlah hotspotnya jauh di luar rentang data latih.

---

## Menjalankan Secara Lokal

Prasyarat: Docker, Docker Compose, Python 3.12, API key [FIRMS](https://firms.modaps.eosdis.nasa.gov/api/map_key/) dan [GFW](https://data-api.globalforestwatch.org/).

```bash
git clone https://github.com/0Raja0-RA/firewatch-nusantara.git
cd firewatch-nusantara
sed "s/^AIRFLOW_UID=.*/AIRFLOW_UID=$(id -u)/" .env.example > .env
nano .env                       # isi FIRMS_MAP_KEY dan GFW_API_KEY
bash scripts/deploy.sh          # build, migrasi, jalankan Airflow
```

Buka <http://localhost:8080> (`airflow` / `airflow`, hanya untuk lab lokal), lalu jalankan DAG `firewatch_pipeline`.

<details>
<summary><b>Menjalankan tanpa Airflow dan menguji</b></summary>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

python -m src.ingestion.firms --start 2023-01-01 --end 2026-12-14
python -m src.ingestion.gfw --start 2023-01-01 --end 2026-12-14
python -m src.validation.validate
python -m src.transformation.transform
python -m src.modeling.build_warehouse
python -m src.analytics.run

ruff check . && python -m pytest
bash scripts/test_dag.sh
```

</details>

---

## Demonstrasi

### Orkestrasi

<img src="docs/screenshots/airflow-run-sukses.png" alt="Run sukses di Airflow" width="100%">

### Kegagalan, alert, dan pemulihan

API key GFW sengaja dibuat salah. Task gagal setelah tiga percobaan, task sesudahnya tidak dijalankan, dan alert terkirim. Setelah key dikembalikan, task di-clear dan run yang sama berhasil.

<table>
<tr>
<td align="center" width="65%"><img src="docs/screenshots/airflow-kegagalan.png" alt="Task gagal"><br><sub>ingest_gfw gagal, task sesudahnya upstream_failed</sub></td>
<td align="center" width="35%"><img src="docs/screenshots/discord-alert.png" alt="Alert Discord"><br><sub>Alert gagal dan pemulihan</sub></td>
</tr>
</table>

### CI/CD

<table>
<tr>
<td align="center" width="50%"><img src="docs/screenshots/ci-sukses.png" alt="CI sukses"><br><sub>Empat job lolos</sub></td>
<td align="center" width="50%"><img src="docs/screenshots/ci-gagal.png" alt="CI gagal"><br><sub>Test gagal, deploy dilewati</sub></td>
</tr>
</table>

### Kualitas data dan keterlacakan

<table>
<tr>
<td align="center" width="50%"><img src="docs/screenshots/quarantine.png" alt="Quarantine"><br><sub>Baris tidak valid beserta alasannya</sub></td>
<td align="center" width="50%"><img src="docs/screenshots/data-lineage.png" alt="Data lineage"><br><sub>Satu angka ditelusuri sampai file raw</sub></td>
</tr>
<tr>
<td align="center" width="50%"><img src="docs/screenshots/erd-star-schema.png" alt="Star schema"><br><sub>Star schema di DuckDB</sub></td>
<td align="center" width="50%"><img src="docs/screenshots/pipeline-health.png" alt="Pipeline health"><br><sub>Ringkasan kesehatan pipeline</sub></td>
</tr>
</table>

---

## Struktur Proyek

```text
.
├── .github/workflows/ci.yml   # lint, test, DAG test, deploy-check
├── dags/                      # DAG Airflow
├── src/
│   ├── ingestion/             # FIRMS, GFW, HTTP client
│   ├── validation/            # data contract dan quarantine
│   ├── transformation/        # cleaning dan spatial join
│   ├── modeling/              # pembangun warehouse
│   ├── analytics/             # fitur, forecasting, anomali
│   └── monitoring/            # alert dan metrik
├── sql/star_schema.sql
├── tests/                     # unit, data_quality, dags
├── scripts/                   # deploy, health, lineage, smoke test
├── docs/                      # arsitektur, kamus data, hasil, screenshot
├── data/sample/               # contoh data
└── docker-compose.yml
```

---

## Keterbatasan

- Hotspot bukan kebakaran yang sudah terkonfirmasi, dan asap atau awan dapat menutupi deteksi.
- Data sejak September 2026 masih versi NRT, sehingga sumber panas non-vegetasi belum dapat disaring.
- Riwayat latih hanya tiga tahun, dan model tidak mampu mengikuti musim ekstrem.
- Alert terbaru dapat datang terlambat atau direvisi.
- Deploy ke mesin tujuan masih manual (`git pull` lalu `scripts/deploy.sh`).

---

## Sumber Data dan Lisensi

| Sumber | Lisensi |
|---|---|
| [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/) VIIRS NOAA-20 | Data terbuka NASA, dengan acknowledgement FIRMS |
| [Global Forest Watch](https://data-api.globalforestwatch.org/) integrated alerts (WRI) | CC BY 4.0 |
| [geoBoundaries](https://www.geoboundaries.org/) IDN ADM2 (William & Mary geoLab) | CC BY 3.0 IGO |

We acknowledge the use of data from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's Earth Science Data and Information System (ESDIS).

---

<div align="center">

Proyek akhir mata kuliah **Data Processing Workflow**, PENS

</div>
