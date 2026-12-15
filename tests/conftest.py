from __future__ import annotations

import pandas as pd
import pytest

from entrance_pipeline.extract import SOURCE_COLUMNS
from entrance_pipeline.transform import to_geodataframe
from entrance_pipeline.validate import validate_entrances


def make_raw(rows: list[dict]) -> pd.DataFrame:
    base = {c: None for c in SOURCE_COLUMNS}
    base.update({"entrance_type": "Stair", "entry_allowed": "YES", "exit_allowed": "YES"})
    return pd.DataFrame([{**base, **r} for r in rows]).astype("string")


@pytest.fixture
def raw_rows() -> list[dict]:
    return [
        {"station_id": "1", "stop_name": "A St", "entrance_latitude": "40.7500",
         "entrance_longitude": "-73.9900"},
        {"station_id": "1", "stop_name": "A St", "entrance_latitude": "40.7505",
         "entrance_longitude": "-73.9895"},
        {"station_id": "2", "stop_name": "B Av", "entrance_latitude": "40.6800",
         "entrance_longitude": "-73.9700"},
    ]


@pytest.fixture
def to_gdf():
    def _build(rows: list[dict]):
        return to_geodataframe(validate_entrances(make_raw(rows), max_reject_ratio=1.0).clean)

    return _build
