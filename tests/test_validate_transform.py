import pytest
from conftest import make_raw

from entrance_pipeline.validate import DataValidationError, validate_entrances


def test_clean_rows_pass(raw_rows):
    result = validate_entrances(make_raw(raw_rows))
    assert len(result.clean) == 3
    assert result.rejected.empty
    assert result.clean["entry_allowed"].tolist() == [True, True, True]


def test_bad_rows_are_quarantined_with_reasons(raw_rows):
    rows = raw_rows + [
        {"station_id": "3", "stop_name": "Nassau", "entrance_latitude": "40.73",
         "entrance_longitude": "-73.50"},
        {"station_id": "4", "stop_name": "Blank", "entrance_latitude": "",
         "entrance_longitude": "-73.95"},
        {"station_id": None, "stop_name": "No ID", "entrance_latitude": "40.75",
         "entrance_longitude": "-73.95"},
        raw_rows[0],
    ]
    result = validate_entrances(make_raw(rows), max_reject_ratio=1.0)
    assert len(result.clean) == 3
    assert sorted(result.rejected["reject_reason"]) == [
        "exact_duplicate", "missing_or_bad_coordinates", "missing_station_id", "outside_nyc_bbox",
    ]


def test_entrance_far_from_its_station_is_rejected(raw_rows):
    # Newark is inside the loose NYC bounding box, so only the station check catches it.
    station = [
        {"station_id": "7", "stop_name": "C St", "entrance_latitude": lat,
         "entrance_longitude": lon}
        for lat, lon in [("40.7500", "-73.9900"), ("40.7504", "-73.9903"),
                         ("40.7497", "-73.9896"), ("40.7357", "-74.1724")]
    ]
    result = validate_entrances(make_raw(raw_rows + station), max_reject_ratio=1.0)
    assert result.rejected["reject_reason"].tolist() == ["far_from_station"]
    assert result.rejected["entrance_longitude"].tolist() == ["-74.1724"]


def test_too_many_rejects_fails_the_run(raw_rows):
    rows = raw_rows + [{"station_id": "9", "stop_name": "X", "entrance_latitude": "0",
                        "entrance_longitude": "0"}]
    with pytest.raises(DataValidationError):
        validate_entrances(make_raw(rows), max_reject_ratio=0.05)


def test_missing_required_column_fails(raw_rows):
    with pytest.raises(DataValidationError):
        validate_entrances(make_raw(raw_rows).drop(columns="station_id"))


def test_projection_gives_state_plane_feet(to_gdf, raw_rows):
    gdf = to_gdf(raw_rows)
    # The two A St points are ~0.0005 deg apart in lat and lon: roughly 230 ft.
    dx = gdf.loc[1, "x_ft"] - gdf.loc[0, "x_ft"]
    dy = gdf.loc[1, "y_ft"] - gdf.loc[0, "y_ft"]
    assert 200 < (dx**2 + dy**2) ** 0.5 < 260
    # Midtown Manhattan sits near x ~ 988,000 ft, y ~ 213,000 ft in EPSG:2263.
    assert 980_000 < gdf.loc[0, "x_ft"] < 995_000
    assert 205_000 < gdf.loc[0, "y_ft"] < 220_000
