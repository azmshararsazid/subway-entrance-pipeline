"""Report: a GeoJSON of changes (opens in QGIS or ArcGIS Pro) and a short Markdown summary."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Point


def _geometry(row: pd.Series):
    if row["change_type"] == "added":
        return Point(row["new_lon"], row["new_lat"])
    if row["change_type"] == "removed":
        return Point(row["old_lon"], row["old_lat"])
    if row["change_type"] == "moved":
        return LineString([(row["old_lon"], row["old_lat"]), (row["new_lon"], row["new_lat"])])
    return Point(row["new_lon"], row["new_lat"])


def write_reports(
    changes: pd.DataFrame,
    summary: dict[str, int],
    checks: dict[str, int],
    out_dir: Path,
    snapshot_date: str,
) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    if not changes.empty:
        gdf = gpd.GeoDataFrame(
            changes, geometry=changes.apply(_geometry, axis=1), crs="EPSG:4326"
        )
        geojson = out_dir / f"changes_{snapshot_date}.geojson"
        gdf.to_file(geojson, driver="GeoJSON")
        paths["geojson"] = geojson

    lines = [
        f"# Subway entrance changes: {snapshot_date}",
        "",
        "## Validation",
        "",
        *[f"- {k}: {v}" for k, v in checks.items()],
        "",
        "## Changes",
        "",
    ]
    if summary.get("baseline"):
        lines.append("First load. Baseline saved; changes will be reported from the next run.")
    else:
        lines += [f"- {k}: {summary.get(k, 0)}" for k in
                  ("added", "removed", "moved", "attributes_changed", "unchanged")]
        if not changes.empty:
            top = (
                changes.groupby(["stop_name", "change_type"]).size()
                .unstack(fill_value=0).assign(total=lambda d: d.sum(axis=1))
                .sort_values("total", ascending=False).head(10)
            )
            header = ["station", *top.columns]
            lines += ["", "## Stations with the most changes", "",
                      "| " + " | ".join(header) + " |",
                      "|" + "---|" * len(header)]
            for name, vals in top.iterrows():
                lines.append("| " + " | ".join([str(name), *map(str, vals.tolist())]) + " |")
    md = out_dir / f"summary_{snapshot_date}.md"
    md.write_text("\n".join(lines) + "\n")
    paths["summary"] = md
    return paths
