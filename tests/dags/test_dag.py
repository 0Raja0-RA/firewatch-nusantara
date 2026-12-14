"""Uji struktur DAG. Butuh Airflow, jadi dijalankan di dalam container:

    bash scripts/test_dag.sh
"""

from pathlib import Path

import pytest

pytest.importorskip("airflow")
from airflow.models import DagBag  # noqa: E402

DAGS_DIR = Path(__file__).resolve().parents[2] / "dags"


@pytest.fixture(scope="module")
def dagbag():
    return DagBag(str(DAGS_DIR), include_examples=False)


@pytest.fixture(scope="module")
def dag(dagbag):
    return dagbag.dags["firewatch_pipeline"]


def test_dag_diimpor_tanpa_error(dagbag):
    assert dagbag.import_errors == {}


def test_enam_task_terpisah(dag):
    assert set(dag.task_ids) == {
        "ingest_firms", "ingest_gfw", "validate",
        "transform", "build_warehouse", "check_warehouse",
    }


def test_urutan_dependensi(dag):
    upstream = {t.task_id: t.upstream_task_ids for t in dag.tasks}
    assert upstream["ingest_firms"] == set()
    assert upstream["ingest_gfw"] == set()
    assert upstream["validate"] == {"ingest_firms", "ingest_gfw"}
    assert upstream["transform"] == {"validate"}
    assert "transform" in upstream["build_warehouse"]
    assert upstream["check_warehouse"] == {"build_warehouse"}


def test_jadwal_harian_tanpa_catchup(dag):
    assert dag.schedule_interval == "0 6 * * *"
    assert dag.timezone.name == "Asia/Jakarta"
    assert dag.catchup is False
    assert dag.max_active_runs == 1


def test_retry_dan_batas_waktu(dag):
    assert all(t.retries == 2 for t in dag.tasks)
    assert dag.get_task("ingest_firms").execution_timeout is not None
    assert dag.get_task("ingest_gfw").execution_timeout is not None


def test_parameter_boleh_dikosongkan(dag):
    assert dag.params.validate() == {"start": None, "end": None, "regions": None}


def test_alert_dan_metrik_terpasang(dag):
    assert all(t.on_failure_callback is not None for t in dag.tasks)
    assert dag.on_success_callback is not None
    assert dag.on_failure_callback is not None
