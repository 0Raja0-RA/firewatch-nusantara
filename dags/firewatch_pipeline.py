"""DAG harian Firewatch Nusantara.

ingest_firms, ingest_gfw -> validate -> transform -> build_warehouse -> check_warehouse

Manual: Trigger DAG w/ config untuk mengisi start, end, dan regions (opsional).
Semua task aman dijalankan ulang: raw ditimpa per partisi, lapisan lain dibangun ulang.
"""

import os
from datetime import date, timedelta

import pendulum
from airflow.decorators import dag, task
from airflow.models.param import Param

from src.monitoring.callbacks import run_finished, task_failed

PROJECT_DIR = "/opt/firewatch"
INITIAL_DAYS = 7  # rentang awal bila belum ada watermark


def _dates(params, module):
    """Tanggal dari parameter run; tanpa parameter berarti incremental via watermark."""
    start = date.fromisoformat(params["start"]) if params["start"] else None
    end = date.fromisoformat(params["end"]) if params["end"] else None
    if start is None and module.read_watermark() is None:
        start = (end or date.today()) - timedelta(days=INITIAL_DAYS)
    return start, end


@dag(
    dag_id="firewatch_pipeline",
    description="Hotspot FIRMS dan alert GFW ke star schema DuckDB",
    schedule="0 6 * * *",  # setiap hari 06.00 WIB
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Jakarta"),
    catchup=False,
    max_active_runs=1,  # DuckDB dan file raw hanya boleh punya satu penulis
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "on_failure_callback": task_failed,  # alert setelah retry habis
    },
    on_success_callback=run_finished,  # metrik run + notifikasi
    on_failure_callback=run_finished,
    params={
        "start": Param(None, type=["null", "string"], description="YYYY-MM-DD"),
        "end": Param(None, type=["null", "string"], description="YYYY-MM-DD"),
        "regions": Param(None, type=["null", "array"], description="Kosong = semua kabupaten/kota"),
    },
    tags=["karhutla"],
)
def firewatch_pipeline():
    @task(execution_timeout=timedelta(minutes=30))
    def ingest_firms(params=None):
        os.chdir(PROJECT_DIR)
        from src.ingestion import firms

        return firms.run(*_dates(params, firms))

    @task(execution_timeout=timedelta(hours=1))
    def ingest_gfw(params=None):
        os.chdir(PROJECT_DIR)
        from src.ingestion import gfw

        return gfw.run(*_dates(params, gfw), params["regions"] or None)

    @task
    def validate():
        os.chdir(PROJECT_DIR)
        from src.validation.contracts import CONTRACTS
        from src.validation.validate import validate as run_validate

        return {source: run_validate(source) for source in CONTRACTS}

    @task
    def transform():
        os.chdir(PROJECT_DIR)
        from src.transformation.transform import transform as run_transform

        return run_transform()["hotspot"]

    @task
    def build_warehouse():
        os.chdir(PROJECT_DIR)
        from src.modeling.build_warehouse import build

        return build()

    @task
    def check_warehouse(counts):
        """Gerbang kualitas terakhir: tabel fakta utama tidak boleh kosong."""
        if counts["fact_hotspot"] == 0 or counts["dim_region"] == 0:
            raise ValueError(f"Warehouse tidak lengkap: {counts}")
        return counts

    checked = validate()
    [ingest_firms(), ingest_gfw()] >> checked
    warehouse = build_warehouse()
    checked >> transform() >> warehouse
    check_warehouse(warehouse)


firewatch_pipeline()
