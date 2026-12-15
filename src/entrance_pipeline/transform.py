"""Transform: build point geometry and project to State Plane (feet) for distance math."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

from .config import SOURCE_CRS, TARGET_CRS

OUTPUT_COLUMNS = [
    "station_id",
    "complex_id",
    "gtfs_stop_id",
    "stop_name",
    "constituent_station_name",
    "borough",
    "division",
    "line",
    "daytime_routes",
    "entrance_type",
    "entry_allowed",
    "exit_allowed",
    "lon",
    "lat",
    "x_ft",
    "y_ft",
]


def to_geodataframe(clean: pd.DataFrame) -> gpd.GeoDataFrame:
    """Points in WGS 1984 for storage, plus State Plane x/y in feet for analysis."""
    gdf = gpd.GeoDataFrame(
        clean.copy(),
        geometry=gpd.points_from_xy(clean["lon"], clean["lat"]),
        crs=SOURCE_CRS,
    )
    projected = gdf.geometry.to_crs(TARGET_CRS)
    gdf["x_ft"] = projected.x.round(2)
    gdf["y_ft"] = projected.y.round(2)
    return gdf[OUTPUT_COLUMNS + ["geometry"]]
