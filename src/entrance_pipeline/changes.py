"""Change detection between two snapshots.

The source data has no stable entrance ID, so entrances are matched spatially. Within each
station, an optimal one-to-one assignment (Hungarian algorithm) pairs old and new points by
distance in feet. Pairs inside the tolerance are unchanged, pairs farther apart (up to a
maximum) are moves, and anything left over is an addition or a removal.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from .config import MAX_MOVE_FT, UNCHANGED_TOLERANCE_FT

ATTRIBUTE_COLUMNS = ["entrance_type", "entry_allowed", "exit_allowed"]

CHANGE_COLUMNS = [
    "change_type",
    "station_id",
    "stop_name",
    "entrance_type",
    "old_lon",
    "old_lat",
    "new_lon",
    "new_lat",
    "distance_ft",
    "changed_attributes",
]

_NO_MATCH = 1e12


def _row(change_type: str, old: pd.Series | None, new: pd.Series | None, **extra) -> dict:
    ref = new if new is not None else old
    return {
        "change_type": change_type,
        "station_id": ref["station_id"],
        "stop_name": ref["stop_name"],
        "entrance_type": ref["entrance_type"],
        "old_lon": None if old is None else old["lon"],
        "old_lat": None if old is None else old["lat"],
        "new_lon": None if new is None else new["lon"],
        "new_lat": None if new is None else new["lat"],
        "distance_ft": extra.get("distance_ft"),
        "changed_attributes": extra.get("changed_attributes"),
    }


def _attr_diff(old: pd.Series, new: pd.Series) -> list[str]:
    diffs = []
    for col in ATTRIBUTE_COLUMNS:
        a, b = old[col], new[col]
        if pd.isna(a) and pd.isna(b):
            continue
        if pd.isna(a) or pd.isna(b) or a != b:
            diffs.append(col)
    return diffs


def match_station(
    old: pd.DataFrame,
    new: pd.DataFrame,
    tolerance_ft: float = UNCHANGED_TOLERANCE_FT,
    max_move_ft: float = MAX_MOVE_FT,
) -> tuple[list[dict], int]:
    """Match one station's entrances. Returns (change rows, count of unchanged)."""
    rows: list[dict] = []
    unchanged = 0
    matched_old: set[int] = set()
    matched_new: set[int] = set()

    if len(old) and len(new):
        dist = cdist(old[["x_ft", "y_ft"]].to_numpy(), new[["x_ft", "y_ft"]].to_numpy())
        cost = np.where(dist <= max_move_ft, dist, _NO_MATCH)
        for i, j in zip(*linear_sum_assignment(cost)):
            if cost[i, j] >= _NO_MATCH:
                continue
            matched_old.add(i)
            matched_new.add(j)
            o, n, d = old.iloc[i], new.iloc[j], float(dist[i, j])
            diffs = _attr_diff(o, n)
            if d > tolerance_ft:
                rows.append(
                    _row("moved", o, n, distance_ft=round(d, 1),
                         changed_attributes=",".join(diffs) or None)
                )
            elif diffs:
                rows.append(
                    _row("attributes_changed", o, n, distance_ft=round(d, 1),
                         changed_attributes=",".join(diffs))
                )
            else:
                unchanged += 1

    for i in range(len(old)):
        if i not in matched_old:
            rows.append(_row("removed", old.iloc[i], None))
    for j in range(len(new)):
        if j not in matched_new:
            rows.append(_row("added", None, new.iloc[j]))
    return rows, unchanged


def detect_changes(
    previous: pd.DataFrame | None,
    current: pd.DataFrame,
    tolerance_ft: float = UNCHANGED_TOLERANCE_FT,
    max_move_ft: float = MAX_MOVE_FT,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Compare two snapshots. With no previous snapshot, this is a baseline load."""
    summary = {"added": 0, "removed": 0, "moved": 0, "attributes_changed": 0, "unchanged": 0}
    if previous is None or previous.empty:
        return pd.DataFrame(columns=CHANGE_COLUMNS), summary | {"baseline": 1}

    rows: list[dict] = []
    old_groups = dict(tuple(previous.groupby("station_id", sort=False)))
    new_groups = dict(tuple(current.groupby("station_id", sort=False)))
    empty = current.iloc[0:0]
    for station in sorted(set(old_groups) | set(new_groups)):
        station_rows, unchanged = match_station(
            old_groups.get(station, empty),
            new_groups.get(station, empty),
            tolerance_ft,
            max_move_ft,
        )
        rows.extend(station_rows)
        summary["unchanged"] += unchanged

    changes = pd.DataFrame(rows, columns=CHANGE_COLUMNS)
    for kind, count in changes["change_type"].value_counts().items():
        summary[kind] = int(count)
    return changes, summary
