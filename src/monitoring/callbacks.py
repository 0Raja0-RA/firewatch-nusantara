"""Callback Airflow: alert saat task gagal dan catatan metrik tiap run."""

import json

from src.monitoring.alert import monitor_dir, notify, redact


def task_failed(context):
    """Dipanggil setelah seluruh retry habis."""
    ti = context["task_instance"]
    notify(
        "🔴 Firewatch: task GAGAL\n"
        f"task: {ti.task_id}\n"
        f"run: {context['run_id']}\n"
        f"percobaan: {ti.try_number}\n"
        f"error: {str(context.get('exception'))[:300]}"
    )


def run_metrics(dag_run, tasks, results):
    """Ringkas satu run. tasks: daftar task instance, results: nilai XCom per task."""
    duration = None
    if dag_run.start_date and dag_run.end_date:
        duration = round((dag_run.end_date - dag_run.start_date).total_seconds(), 1)
    return {
        "run_id": dag_run.run_id,
        "state": str(dag_run.state),
        "finished_at": dag_run.end_date.isoformat() if dag_run.end_date else None,
        "duration_s": duration,
        "task_duration_s": {t.task_id: round(t.duration or 0, 1) for t in tasks},
        "failed_tasks": sorted(t.task_id for t in tasks if str(t.state) == "failed"),
        "rows_firms": results.get("ingest_firms"),
        "rows_gfw": results.get("ingest_gfw"),
        "quarantine": {
            source: summary["quarantine"]
            for source, summary in (results.get("validate") or {}).items()
        },
        "warehouse": results.get("build_warehouse"),
    }


def run_finished(context):
    """Callback level DAG, untuk run sukses maupun gagal."""
    dag_run = context["dag_run"]
    tasks = dag_run.get_task_instances()
    results = {t.task_id: t.xcom_pull(task_ids=t.task_id) for t in tasks}
    metrics = run_metrics(dag_run, tasks, results)

    monitor_dir().mkdir(parents=True, exist_ok=True)
    with open(monitor_dir() / "runs.jsonl", "a", encoding="utf-8") as fh:
        fh.write(redact(json.dumps(metrics)) + "\n")

    if metrics["state"] == "success":
        warehouse = metrics["warehouse"] or {}
        notify(
            "🟢 Firewatch: run sukses\n"
            f"run: {metrics['run_id']}\n"
            f"durasi: {metrics['duration_s']} detik\n"
            f"fact_hotspot: {warehouse.get('fact_hotspot')}\n"
            f"quarantine: {metrics['quarantine']}"
        )
