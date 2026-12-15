"""End to end: two synthetic snapshots through extract, validate, detect, load, and report."""

import importlib.util
import json
from pathlib import Path

import duckdb

from entrance_pipeline.config import Settings
from entrance_pipeline.pipeline import run

ROOT = Path(__file__).resolve().parents[1]


def _demo(tmp_path):
    spec = importlib.util.spec_from_file_location("demo", ROOT / "examples" / "make_demo_data.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    a = demo.base_rows()
    demo.write(tmp_path / "a.csv", a)
    demo.write(tmp_path / "b.csv", demo.snapshot_b(a))
    return tmp_path / "a.csv", tmp_path / "b.csv"


def test_two_runs_end_to_end(tmp_path):
    a, b = _demo(tmp_path)
    settings = Settings(tmp_path / "data", tmp_path / "data" / "wh.duckdb")

    first = run(settings, "2026-12-01", a)
    assert first["summary"]["baseline"] == 1

    second = run(settings, "2026-12-08", b)
    s = second["summary"]
    assert (s["added"], s["removed"], s["moved"], s["attributes_changed"]) == (1, 1, 1, 1)
    assert s["unchanged"] == 21

    checks = json.loads((settings.data_dir / "staged" / "checks_2026-12-08.json").read_text())
    assert checks["rejected_far_from_station"] == 1
    assert Path(second["reports"]["geojson"]).exists()

    # Re-running a date replaces its rows instead of duplicating them.
    run(settings, "2026-12-08", b)
    con = duckdb.connect(str(settings.warehouse_path))
    counts = dict(con.execute(
        "SELECT snapshot_date::VARCHAR, count(*) FROM entrance_snapshots GROUP BY 1"
    ).fetchall())
    assert counts == {"2026-12-01": 24, "2026-12-08": 24}
    assert con.execute("SELECT count(*) FROM pipeline_runs").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM entrances_current").fetchone()[0] == 24
