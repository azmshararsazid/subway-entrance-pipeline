"""Extract: pull the entrance dataset from the Socrata API and save a raw snapshot."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import SODA_URL

log = logging.getLogger(__name__)

SOURCE_COLUMNS = [
    "division",
    "line",
    "borough",
    "stop_name",
    "complex_id",
    "constituent_station_name",
    "station_id",
    "gtfs_stop_id",
    "daytime_routes",
    "entrance_type",
    "entry_allowed",
    "exit_allowed",
    "entrance_latitude",
    "entrance_longitude",
]


def _session() -> requests.Session:
    retry = Retry(
        total=5,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_entrances(
    app_token: str | None = None,
    page_size: int = 5000,
    session: requests.Session | None = None,
    url: str = SODA_URL,
) -> pd.DataFrame:
    """Download every row, paging through the API. Returns all source columns as text."""
    session = session or _session()
    headers = {"X-App-Token": app_token} if app_token else {}
    rows: list[dict] = []
    offset = 0
    while True:
        params = {"$limit": page_size, "$offset": offset, "$order": ":id"}
        resp = session.get(url, params=params, headers=headers, timeout=60)
        resp.raise_for_status()
        batch = resp.json()
        rows.extend(batch)
        log.info("Fetched %d rows (offset %d)", len(batch), offset)
        if len(batch) < page_size:
            break
        offset += page_size
    return normalize_columns(pd.DataFrame(rows))


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the known source columns, adding any the API left out (all-null fields)."""
    df = df.copy()
    for col in SOURCE_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[SOURCE_COLUMNS].astype("string")


def read_source_file(path: Path) -> pd.DataFrame:
    """Read a CSV export (from the data.ny.gov download button) instead of calling the API."""
    df = pd.read_csv(path, dtype=str)
    # The portal's CSV export uses display names ("Station ID"); convert to API field names.
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    return normalize_columns(df)


def save_raw_snapshot(df: pd.DataFrame, data_dir: Path, snapshot_date: str) -> Path:
    path = Path(data_dir) / "raw" / f"entrances_{snapshot_date}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    log.info("Saved raw snapshot: %s (%d rows)", path, len(df))
    return path
