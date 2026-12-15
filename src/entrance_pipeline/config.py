"""Pipeline settings and constants."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# MTA Subway Entrances and Exits: 2024, published on data.ny.gov (Socrata).
DATASET_ID = "i9wp-a4ja"
SODA_URL = f"https://data.ny.gov/resource/{DATASET_ID}.json"

SOURCE_CRS = "EPSG:4326"  # WGS 1984, as published
TARGET_CRS = "EPSG:2263"  # NAD83 / New York Long Island (US feet), for distances in feet

# Loose bounding box around the five boroughs: (min_lon, min_lat, max_lon, max_lat).
NYC_BBOX = (-74.27, 40.49, -73.68, 40.92)

# Change detection thresholds, in feet.
UNCHANGED_TOLERANCE_FT = 15.0  # matched points closer than this are "unchanged"
MAX_MOVE_FT = 500.0  # matched points farther than this are treated as removed + added

# Entrances farther than this from the rest of their station are rejected as likely errors.
MAX_STATION_DIST_FT = 2500.0

# Fail the run if more than this share of rows are rejected by validation.
MAX_REJECT_RATIO = 0.05


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    warehouse_path: Path
    app_token: str | None = None

    @classmethod
    def from_env(cls) -> Settings:
        data_dir = Path(os.environ.get("ENTRANCE_DATA_DIR", "data"))
        warehouse = Path(os.environ.get("ENTRANCE_WAREHOUSE", data_dir / "warehouse.duckdb"))
        return cls(
            data_dir=data_dir,
            warehouse_path=warehouse,
            app_token=os.environ.get("SOCRATA_APP_TOKEN") or None,
        )
