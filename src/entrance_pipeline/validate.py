"""Validate: row-level checks that quarantine bad records, plus run-level checks that fail fast."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import MAX_REJECT_RATIO, MAX_STATION_DIST_FT, NYC_BBOX

REQUIRED_COLUMNS = ["station_id", "stop_name", "entrance_latitude", "entrance_longitude"]

_TRUE = {"yes", "y", "true", "1"}
_FALSE = {"no", "n", "false", "0"}


class DataValidationError(Exception):
    """Raised when a snapshot is too broken to load."""


@dataclass
class ValidationResult:
    clean: pd.DataFrame
    rejected: pd.DataFrame
    checks: dict[str, int] = field(default_factory=dict)


def _to_bool(series: pd.Series) -> pd.Series:
    s = series.astype("string").str.strip().str.lower()
    out = pd.Series(pd.NA, index=series.index, dtype="boolean")
    out[s.isin(_TRUE)] = True
    out[s.isin(_FALSE)] = False
    return out


def _far_from_station(work: pd.DataFrame, reason: pd.Series, max_ft: float) -> pd.Series:
    """Flag entrances far from the median location of their station's other entrances.

    A bounding box can't tell Newark from Staten Island, but an entrance 2,500+ ft from the
    rest of its station is almost always a typo or a swapped coordinate. Needs 3+ entrances.
    """
    ok = reason.isna()
    grp = work[ok].groupby("station_id")
    med_lat = grp["lat"].transform("median")
    med_lon = grp["lon"].transform("median")
    size = grp["lat"].transform("size")
    dy = (work.loc[ok, "lat"] - med_lat) * 364_000
    dx = (work.loc[ok, "lon"] - med_lon) * 364_000 * np.cos(np.radians(med_lat))
    far = ((dx**2 + dy**2) ** 0.5 > max_ft) & (size >= 3)
    return far.reindex(work.index, fill_value=False)


def validate_entrances(
    df: pd.DataFrame,
    bbox: tuple[float, float, float, float] = NYC_BBOX,
    min_rows: int = 1,
    max_reject_ratio: float = MAX_REJECT_RATIO,
    max_station_dist_ft: float = MAX_STATION_DIST_FT,
) -> ValidationResult:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise DataValidationError(f"Missing required columns: {missing}")
    if len(df) < min_rows:
        raise DataValidationError(f"Only {len(df)} rows, expected at least {min_rows}")

    work = df.copy()
    for col in work.columns:
        if pd.api.types.is_string_dtype(work[col]):
            work[col] = work[col].str.strip().replace("", pd.NA)

    work["lat"] = pd.to_numeric(work["entrance_latitude"], errors="coerce")
    work["lon"] = pd.to_numeric(work["entrance_longitude"], errors="coerce")

    min_lon, min_lat, max_lon, max_lat = bbox
    reason = pd.Series(pd.NA, index=work.index, dtype="string")

    def flag(mask: pd.Series, text: str) -> None:
        reason[mask & reason.isna()] = text

    flag(work["station_id"].isna(), "missing_station_id")
    flag(work["lat"].isna() | work["lon"].isna(), "missing_or_bad_coordinates")
    outside = ~work["lon"].between(min_lon, max_lon) | ~work["lat"].between(min_lat, max_lat)
    flag(outside & work["lat"].notna() & work["lon"].notna(), "outside_nyc_bbox")
    flag(work.duplicated(subset=list(df.columns), keep="first"), "exact_duplicate")
    flag(_far_from_station(work, reason, max_station_dist_ft), "far_from_station")

    work["entry_allowed"] = _to_bool(work["entry_allowed"])
    work["exit_allowed"] = _to_bool(work["exit_allowed"])

    rejected = work[reason.notna()].assign(reject_reason=reason[reason.notna()])
    clean = work[reason.isna()].reset_index(drop=True)

    checks = {"rows_in": len(df), "rows_clean": len(clean), "rows_rejected": len(rejected)}
    checks.update({f"rejected_{k}": int(v) for k, v in rejected["reject_reason"].value_counts().items()})
    checks["unknown_entry_flag"] = int(clean["entry_allowed"].isna().sum())
    checks["unknown_exit_flag"] = int(clean["exit_allowed"].isna().sum())

    ratio = len(rejected) / len(df)
    if ratio > max_reject_ratio:
        raise DataValidationError(
            f"{ratio:.1%} of rows rejected (limit {max_reject_ratio:.0%}): {checks}"
        )
    return ValidationResult(clean=clean, rejected=rejected.reset_index(drop=True), checks=checks)
