"""Write two small SYNTHETIC snapshots so the pipeline can be demoed offline.

The station names and rough locations are real, but every entrance point is made up.
Snapshot B differs from A in known ways, so the change report is easy to check:
  * one entrance added       (34 St-Herald Sq)
  * one entrance removed     (Fulton St)
  * one entrance moved ~120 ft (Times Sq-42 St)
  * one attribute change     (Union Sq, entry_allowed YES -> NO)
  * one 5 ft GPS jitter      (Atlantic Av) that should count as unchanged
  * one bad row               (coordinates in New Jersey) that validation rejects

Usage:  python examples/make_demo_data.py examples/
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

FT_PER_DEG_LAT = 364_000.0

STATIONS = [
    # station_id, complex_id, stop_name, borough, routes, lat, lon
    ("9001", "611", "Times Sq-42 St", "M", "1 2 3 7 N Q R W S", 40.7557, -73.9871),
    ("9002", "607", "34 St-Herald Sq", "M", "B D F M N Q R W", 40.7496, -73.9879),
    ("9003", "602", "14 St-Union Sq", "M", "4 5 6 L N Q R W", 40.7353, -73.9906),
    ("9004", "628", "Fulton St", "M", "2 3 4 5 A C J Z", 40.7102, -74.0076),
    ("9005", "617", "Atlantic Av-Barclays Ctr", "Bk", "2 3 4 5 B D N Q R", 40.6841, -73.9776),
    ("9006", "461", "Jackson Hts-Roosevelt Av", "Q", "7 E F M R", 40.7466, -73.8914),
    ("9007", "604", "149 St-Grand Concourse", "Bx", "2 4 5", 40.8183, -73.9273),
    ("9008", "278", "Court Sq", "Q", "7 E G M", 40.7471, -73.9456),
]
OFFSETS = [(0.0004, 0.0002), (-0.0003, 0.0005), (0.0002, -0.0004)]

HEADER = [
    "Division", "Line", "Borough", "Stop Name", "Complex ID", "Constituent Station Name",
    "Station ID", "GTFS Stop ID", "Daytime Routes", "Entrance Type", "Entry Allowed",
    "Exit Allowed", "Entrance Latitude", "Entrance Longitude",
]


def base_rows() -> list[dict]:
    rows = []
    for sid, cid, name, boro, routes, lat, lon in STATIONS:
        for k, (dlat, dlon) in enumerate(OFFSETS):
            rows.append({
                "Division": "IRT", "Line": "Demo Line", "Borough": boro, "Stop Name": name,
                "Complex ID": cid, "Constituent Station Name": name, "Station ID": sid,
                "GTFS Stop ID": f"D{sid}", "Daytime Routes": routes,
                "Entrance Type": "Stair" if k < 2 else "Elevator",
                "Entry Allowed": "YES", "Exit Allowed": "YES",
                "Entrance Latitude": round(lat + dlat, 6),
                "Entrance Longitude": round(lon + dlon, 6),
            })
    return rows


def snapshot_b(rows: list[dict]) -> list[dict]:
    out = [dict(r) for r in rows]
    # removed: drop Fulton St's elevator
    out = [r for r in out if not (r["Station ID"] == "9004" and r["Entrance Type"] == "Elevator")]
    for r in out:
        if r["Station ID"] == "9001" and r["Entrance Type"] == "Elevator":
            r["Entrance Latitude"] = round(r["Entrance Latitude"] + 120 / FT_PER_DEG_LAT, 6)
        if r["Station ID"] == "9003" and r["Entrance Type"] == "Elevator":
            r["Entry Allowed"] = "NO"
        if r["Station ID"] == "9005" and r["Entrance Type"] == "Elevator":
            r["Entrance Latitude"] = round(r["Entrance Latitude"] + 5 / FT_PER_DEG_LAT, 6)
    added = dict(next(r for r in out if r["Station ID"] == "9002"))
    added.update({"Entrance Type": "Escalator", "Entrance Latitude": 40.7489,
                  "Entrance Longitude": -73.9885})
    bad = dict(added, **{"Entrance Latitude": 40.7357, "Entrance Longitude": -74.1724})
    return out + [added, bad]


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "examples")
    out_dir.mkdir(parents=True, exist_ok=True)
    a = base_rows()
    write(out_dir / "demo_snapshot_a.csv", a)
    write(out_dir / "demo_snapshot_b.csv", snapshot_b(a))
    print(f"Wrote demo snapshots to {out_dir}")
