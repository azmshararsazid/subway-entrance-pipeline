"""Load: write snapshots, changes, and run history to a DuckDB warehouse.

Loads are idempotent: re-running a date replaces that date's rows instead of duplicating them.
Geometry is stored as WKT so the warehouse works without extensions; if DuckDB's spatial
extension is available, the view `entrances_current_geom` exposes a real GEOMETRY column.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

log = logging.getLogger(__name__)

DDL = """
CREATE TABLE IF NOT EXISTS entrance_snapshots (
    snapshot_date DATE NOT NULL,
    station_id VARCHAR NOT NULL,
    complex_id VARCHAR,
    gtfs_stop_id VARCHAR,
    stop_name VARCHAR,
    constituent_station_name VARCHAR,
    borough VARCHAR,
    division VARCHAR,
    line VARCHAR,
    daytime_routes VARCHAR,
    entrance_type VARCHAR,
    entry_allowed BOOLEAN,
    exit_allowed BOOLEAN,
    lon DOUBLE NOT NULL,
    lat DOUBLE NOT NULL,
    x_ft DOUBLE NOT NULL,
    y_ft DOUBLE NOT NULL,
    geom_wkt VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS entrance_changes (
    snapshot_date DATE NOT NULL,
    change_type VARCHAR NOT NULL,
    station_id VARCHAR NOT NULL,
    stop_name VARCHAR,
    entrance_type VARCHAR,
    old_lon DOUBLE,
    old_lat DOUBLE,
    new_lon DOUBLE,
    new_lat DOUBLE,
    distance_ft DOUBLE,
    changed_attributes VARCHAR
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    snapshot_date DATE NOT NULL,
    run_at TIMESTAMP NOT NULL,
    rows_in INTEGER,
    rows_loaded INTEGER,
    rows_rejected INTEGER,
    added INTEGER,
    removed INTEGER,
    moved INTEGER,
    attributes_changed INTEGER,
    unchanged INTEGER,
    baseline BOOLEAN
);

CREATE OR REPLACE VIEW entrances_current AS
SELECT * FROM entrance_snapshots
WHERE snapshot_date = (SELECT max(snapshot_date) FROM entrance_snapshots);
"""

SNAPSHOT_COLUMNS = [
    "station_id", "complex_id", "gtfs_stop_id", "stop_name", "constituent_station_name",
    "borough", "division", "line", "daytime_routes", "entrance_type", "entry_allowed",
    "exit_allowed", "lon", "lat", "x_ft", "y_ft", "geom_wkt",
]


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(DDL)
    _try_spatial_view(con)
    return con


def _try_spatial_view(con: duckdb.DuckDBPyConnection) -> None:
    try:
        con.execute("LOAD spatial;")
    except duckdb.Error:
        try:
            con.execute("INSTALL spatial; LOAD spatial;")
        except duckdb.Error:
            log.info("DuckDB spatial extension not available; geometry stays as WKT.")
            return
    con.execute(
        "CREATE OR REPLACE VIEW entrances_current_geom AS "
        "SELECT *, ST_GeomFromText(geom_wkt) AS geom FROM entrances_current"
    )


def previous_snapshot(con: duckdb.DuckDBPyConnection, before: str) -> pd.DataFrame | None:
    """The most recent snapshot strictly before `before`, or None if there is none."""
    prev_date = con.execute(
        "SELECT max(snapshot_date) FROM entrance_snapshots WHERE snapshot_date < ?", [before]
    ).fetchone()[0]
    if prev_date is None:
        return None
    df = con.execute(
        "SELECT * FROM entrance_snapshots WHERE snapshot_date = ?", [prev_date]
    ).df()
    for col in ("entry_allowed", "exit_allowed"):
        df[col] = df[col].astype("boolean")
    return df


def load_run(
    con: duckdb.DuckDBPyConnection,
    snapshot_date: str,
    gdf,
    changes: pd.DataFrame,
    checks: dict[str, int],
    summary: dict[str, int],
) -> None:
    snap = pd.DataFrame(gdf.drop(columns="geometry"))
    snap["geom_wkt"] = gdf.geometry.to_wkt()
    snap = snap[SNAPSHOT_COLUMNS]
    changes = changes.copy()
    run = pd.DataFrame([{
        "run_at": datetime.now(timezone.utc).replace(tzinfo=None),
        "rows_in": checks.get("rows_in"),
        "rows_loaded": len(snap),
        "rows_rejected": checks.get("rows_rejected"),
        **{k: summary.get(k, 0) for k in
           ("added", "removed", "moved", "attributes_changed", "unchanged")},
        "baseline": bool(summary.get("baseline", 0)),
    }])

    con.begin()
    try:
        for table in ("entrance_snapshots", "entrance_changes", "pipeline_runs"):
            con.execute(f"DELETE FROM {table} WHERE snapshot_date = ?", [snapshot_date])
        con.register("snap_df", snap)
        con.register("changes_df", changes)
        con.register("run_df", run)
        cols = ", ".join(SNAPSHOT_COLUMNS)
        con.execute(
            f"INSERT INTO entrance_snapshots (snapshot_date, {cols}) "
            f"SELECT CAST(? AS DATE), {cols} FROM snap_df", [snapshot_date]
        )
        con.execute(
            "INSERT INTO entrance_changes SELECT CAST(? AS DATE), change_type, station_id, "
            "stop_name, entrance_type, old_lon, old_lat, new_lon, new_lat, distance_ft, "
            "changed_attributes FROM changes_df", [snapshot_date]
        )
        con.execute(
            "INSERT INTO pipeline_runs SELECT CAST(? AS DATE), * FROM run_df", [snapshot_date]
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        for name in ("snap_df", "changes_df", "run_df"):
            con.unregister(name)
    log.info("Loaded %d entrances and %d changes for %s", len(snap), len(changes), snapshot_date)
