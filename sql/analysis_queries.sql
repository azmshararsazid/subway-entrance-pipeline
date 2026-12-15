-- Example queries against the DuckDB warehouse (data/warehouse.duckdb).
-- Run with:  duckdb data/warehouse.duckdb < sql/analysis_queries.sql

-- 1. Run history: how many rows came in, got rejected, and changed each run.
SELECT snapshot_date, rows_in, rows_rejected, added, removed, moved, attributes_changed
FROM pipeline_runs
ORDER BY snapshot_date;

-- 2. Entrances per borough and type in the latest snapshot.
SELECT borough, entrance_type, count(*) AS entrances
FROM entrances_current
GROUP BY ALL
ORDER BY borough, entrances DESC;

-- 3. Stations with no entry-allowed entrance (exit-only stations would be a data issue).
SELECT station_id, any_value(stop_name) AS stop_name, count(*) AS entrances
FROM entrances_current
GROUP BY station_id
HAVING bool_or(coalesce(entry_allowed, false)) = false;

-- 4. Biggest moves ever recorded.
SELECT snapshot_date, stop_name, entrance_type, distance_ft
FROM entrance_changes
WHERE change_type = 'moved'
ORDER BY distance_ft DESC
LIMIT 20;

-- 5. Entrance count over time for one station complex.
SELECT snapshot_date, count(*) AS entrances
FROM entrance_snapshots
WHERE complex_id = '611'  -- swap in any complex_id
GROUP BY snapshot_date
ORDER BY snapshot_date;
