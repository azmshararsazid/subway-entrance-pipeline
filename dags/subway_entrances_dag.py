"""Airflow DAG: weekly NYC subway entrance snapshot, validation, change detection, and load.

Tasks pass file paths through XCom, never DataFrames, so each task stays small and retryable.
Set ENTRANCE_DATA_DIR on the Airflow workers to choose where data and the warehouse live.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

try:  # Airflow 3
    from airflow.sdk import dag, task
except ImportError:  # Airflow 2.x
    from airflow.decorators import dag, task

from entrance_pipeline.config import Settings
from entrance_pipeline.pipeline import step_detect_and_load, step_extract, step_validate_transform

DEFAULT_ARGS = {"retries": 2, "retry_delay": timedelta(minutes=10)}


@dag(
    dag_id="subway_entrances",
    schedule="@weekly",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["spatial", "mta", "open-data"],
)
def subway_entrances():
    @task
    def extract(ds=None) -> str:
        return str(step_extract(Settings.from_env(), ds))

    @task
    def validate_transform(raw_path: str, ds=None) -> str:
        return str(step_validate_transform(Settings.from_env(), ds, Path(raw_path)))

    @task
    def detect_and_load(clean_path: str, ds=None) -> dict:
        return step_detect_and_load(Settings.from_env(), ds, Path(clean_path))

    detect_and_load(validate_transform(extract()))


subway_entrances()
