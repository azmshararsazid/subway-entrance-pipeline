"""Pipeline steps and command line entry point.

Each step reads and writes files, so an orchestrator like Airflow can run them as separate
tasks and pass only paths between them.
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import geopandas as gpd
import pandas as pd

from . import changes as changes_mod
from . import extract, load, report, transform, validate
from .config import Settings

log = logging.getLogger(__name__)


def step_extract(settings: Settings, snapshot_date: str, source_file: Path | None = None) -> Path:
    if source_file:
        df = extract.read_source_file(Path(source_file))
    else:
        df = extract.fetch_entrances(app_token=settings.app_token)
    return extract.save_raw_snapshot(df, settings.data_dir, snapshot_date)


def step_validate_transform(settings: Settings, snapshot_date: str, raw_path: Path) -> Path:
    raw = pd.read_parquet(raw_path)
    result = validate.validate_entrances(raw)
    gdf = transform.to_geodataframe(result.clean)

    staged = settings.data_dir / "staged"
    staged.mkdir(parents=True, exist_ok=True)
    clean_path = staged / f"entrances_{snapshot_date}.parquet"
    gdf.to_parquet(clean_path, index=False)
    if not result.rejected.empty:
        result.rejected.to_csv(staged / f"rejected_{snapshot_date}.csv", index=False)
    (staged / f"checks_{snapshot_date}.json").write_text(json.dumps(result.checks, indent=2))
    log.info("Validation: %s", result.checks)
    return clean_path


def step_load_snowflake(snapshot_date: str, clean_path: Path) -> int:
    """Optional second target. Needs the snowflake extra and SNOWFLAKE_* variables."""
    from .snowflake_load import load_snapshot_to_snowflake

    return load_snapshot_to_snowflake(snapshot_date, gpd.read_parquet(clean_path))


def step_detect_and_load(settings: Settings, snapshot_date: str, clean_path: Path) -> dict:
    gdf = gpd.read_parquet(clean_path)
    for col in ("entry_allowed", "exit_allowed"):
        gdf[col] = gdf[col].astype("boolean")
    checks = json.loads(
        (settings.data_dir / "staged" / f"checks_{snapshot_date}.json").read_text()
    )
    con = load.connect(settings.warehouse_path)
    try:
        previous = load.previous_snapshot(con, snapshot_date)
        changes, summary = changes_mod.detect_changes(previous, gdf)
        load.load_run(con, snapshot_date, gdf, changes, checks, summary)
    finally:
        con.close()

    paths = report.write_reports(
        changes, summary, checks, settings.data_dir / "reports", snapshot_date
    )
    log.info("Changes: %s", summary)
    return {"summary": summary, "reports": {k: str(v) for k, v in paths.items()}}


def run(
    settings: Settings,
    snapshot_date: str,
    source_file: Path | None = None,
    snowflake: bool = False,
) -> dict:
    raw = step_extract(settings, snapshot_date, source_file)
    clean = step_validate_transform(settings, snapshot_date, raw)
    result = step_detect_and_load(settings, snapshot_date, clean)
    if snowflake:
        result["snowflake_rows"] = step_load_snowflake(snapshot_date, clean)
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="NYC subway entrance change pipeline")
    parser.add_argument("--date", default=datetime.now(ZoneInfo("America/New_York")).date().isoformat(), help="snapshot date")
    parser.add_argument("--source-file", type=Path, help="CSV export instead of the live API")
    parser.add_argument("--data-dir", type=Path, help="override ENTRANCE_DATA_DIR")
    parser.add_argument("--snowflake", action="store_true", help="also load to Snowflake")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    if args.data_dir:
        settings = Settings(args.data_dir, args.data_dir / "warehouse.duckdb", settings.app_token)
    result = run(settings, args.date, args.source_file, snowflake=args.snowflake)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
