# NYC Subway Entrance Change Pipeline

A spatial data pipeline that pulls the MTA's subway entrance dataset from NY Open Data, validates it, projects it to State Plane, figures out what changed since the last run, and loads everything into a warehouse with full history.

The hard part: **the source has no entrance ID.** You can't diff two snapshots with a join. So the pipeline matches entrances spatially, station by station, with an optimal one-to-one assignment (the Hungarian algorithm) on distances in feet. That turns two unkeyed point layers into a clean list of additions, removals, moves, and attribute changes.

```
data.ny.gov (Socrata API)
        │
   extract ──► raw snapshot (Parquet)
        │
   validate ──► rejected rows (CSV, with reasons)
        │
   transform ──► WGS 1984 points + State Plane NY Long Island (ft) x/y (GeoParquet)
        │
   detect changes ◄── previous snapshot from the warehouse
        │
   load ──► DuckDB: entrance_snapshots, entrance_changes, pipeline_runs
        │        (optional: Snowflake with GEOGRAPHY)
   report ──► changes GeoJSON (QGIS / ArcGIS Pro) + Markdown summary
```

Orchestrated by an Airflow DAG (`dags/subway_entrances_dag.py`) that runs weekly. Tasks pass file paths through XCom, never DataFrames, so each task is small and retryable.

## What it does

**Validation** quarantines bad rows instead of loading them, and records why:

| Check | Catches |
|---|---|
| `missing_station_id` | rows that can't be matched to a station |
| `missing_or_bad_coordinates` | blank or non-numeric lat/lon |
| `outside_nyc_bbox` | points nowhere near the city (0,0 errors, swapped signs) |
| `far_from_station` | entrances 2,500+ ft from the rest of their station. A bounding box can't tell Newark from Staten Island; this can |
| `exact_duplicate` | repeated rows |

If more than 5% of rows fail, the whole run stops before touching the warehouse.

**Change detection**, per station:

* Matched pairs within 15 ft are **unchanged** (absorbs GPS jitter and re-digitizing noise)
* Matched pairs 15 to 500 ft apart are **moved**
* Matched pairs with a different type or entry/exit flag are **attributes_changed**
* Anything unmatched is **added** or **removed**

Matching is optimal, not greedy. Greedy nearest-neighbor can steal a point that belongs to a different entrance and report a fake long move. There's a test for exactly that case.

**Loading** is idempotent. Re-running a date replaces that date's rows, so backfills and retries never duplicate data. Every run writes a row to `pipeline_runs` for auditing.

## Quick start (offline demo)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

python examples/make_demo_data.py examples
entrance-pipeline --date 2026-12-01 --source-file examples/demo_snapshot_a.csv --data-dir data
entrance-pipeline --date 2026-12-08 --source-file examples/demo_snapshot_b.csv --data-dir data
```

The demo snapshots are synthetic (real station names, made-up points) with known differences baked in. The second run reports 1 added, 1 removed, 1 moved (~120 ft), 1 attribute change, 21 unchanged, and rejects one entrance placed in Newark. See `data/reports/`.

## Run against the live data

```bash
export SOCRATA_APP_TOKEN=...   # optional, free from data.ny.gov; avoids throttling
entrance-pipeline --data-dir data
```

Or download the CSV from https://data.ny.gov/d/i9wp-a4ja and pass it with `--source-file`.

## Run in Airflow

```bash
pip install apache-airflow
export AIRFLOW_HOME=~/airflow ENTRANCE_DATA_DIR=$PWD/data
mkdir -p $AIRFLOW_HOME/dags && cp dags/subway_entrances_dag.py $AIRFLOW_HOME/dags/
airflow standalone
```

Then trigger `subway_entrances` from the UI.

## Optional: Snowflake

```bash
pip install -e ".[snowflake]"
# run sql/snowflake_setup.sql once, then set SNOWFLAKE_ACCOUNT, _USER, _PASSWORD,
# _WAREHOUSE, _DATABASE, _SCHEMA
entrance-pipeline --data-dir data --snowflake
```

Rows land in a staging table through `write_pandas`, then move into `ENTRANCE_SNAPSHOTS` with `TO_GEOGRAPHY`, inside a transaction. The setup script includes an `ST_DWITHIN` example query.

## Query the warehouse

`sql/analysis_queries.sql` has examples: run history, entrances by borough, stations with no entry-allowed entrance, biggest moves, and entrance counts over time.

## Tests

```bash
pytest -q
```

13 tests cover validation rules, State Plane projection, every change type, the optimal-vs-greedy matching case, and a full two-run end-to-end check including idempotent reloads. CI runs lint and tests on every push.

## Project layout

```
src/entrance_pipeline/
    extract.py        Socrata API paging with retries, CSV fallback
    validate.py       row quarantine + run-level fail-fast checks
    transform.py      geometry and EPSG:2263 projection
    changes.py        spatial matching and change classification
    load.py           DuckDB warehouse, idempotent loads
    snowflake_load.py optional Snowflake target
    report.py         GeoJSON + Markdown output
    pipeline.py       steps and CLI
dags/                 Airflow DAG
sql/                  analysis queries, Snowflake setup
tests/                pytest suite
examples/             synthetic demo data generator
```

## Data source

[MTA Subway Entrances and Exits: 2024](https://data.ny.gov/d/i9wp-a4ja), published by the MTA on NY Open Data.
