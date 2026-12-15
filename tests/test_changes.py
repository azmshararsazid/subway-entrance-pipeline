from entrance_pipeline.changes import detect_changes

FT = 1 / 364_000  # degrees of latitude per foot, roughly


def row(sid, lat, lon, **kw):
    return {"station_id": sid, "stop_name": f"S{sid}", "entrance_latitude": str(lat),
            "entrance_longitude": str(lon), **kw}


def test_baseline_when_no_previous(to_gdf, raw_rows):
    changes, summary = detect_changes(None, to_gdf(raw_rows))
    assert changes.empty
    assert summary["baseline"] == 1


def test_identical_snapshots_have_no_changes(to_gdf, raw_rows):
    gdf = to_gdf(raw_rows)
    changes, summary = detect_changes(gdf, gdf)
    assert changes.empty
    assert summary["unchanged"] == 3


def test_add_remove_move_and_jitter(to_gdf):
    old = to_gdf([
        row("1", 40.7500, -73.9900),
        row("1", 40.7510, -73.9900),
        row("2", 40.6800, -73.9700),
        row("3", 40.7000, -73.9500),
    ])
    new = to_gdf([
        row("1", 40.7500 + 5 * FT, -73.9900),    # jitter: unchanged
        row("1", 40.7510 + 120 * FT, -73.9900),  # moved ~120 ft
        row("2", 40.6800, -73.9700),
        row("2", 40.6830, -73.9700),             # added
        # station 3 entrance removed
    ])
    changes, summary = detect_changes(old, new)
    assert summary["unchanged"] == 2
    assert summary["moved"] == 1
    assert summary["added"] == 1
    assert summary["removed"] == 1
    moved = changes[changes.change_type == "moved"].iloc[0]
    assert 110 < moved.distance_ft < 130


def test_far_jump_counts_as_remove_plus_add(to_gdf):
    old = to_gdf([row("1", 40.7500, -73.9900)])
    new = to_gdf([row("1", 40.7500 + 900 * FT, -73.9900)])
    _, summary = detect_changes(old, new, max_move_ft=500)
    assert (summary["moved"], summary["added"], summary["removed"]) == (0, 1, 1)


def test_attribute_change_detected(to_gdf):
    old = to_gdf([row("1", 40.75, -73.99)])
    new = to_gdf([row("1", 40.75, -73.99, entry_allowed="NO")])
    changes, summary = detect_changes(old, new)
    assert summary["attributes_changed"] == 1
    assert changes.iloc[0].changed_attributes == "entry_allowed"


def test_matching_is_optimal_not_greedy(to_gdf):
    # Greedy nearest-first would pair old[0] with new[0] and leave old[1] with a long move.
    old = to_gdf([row("1", 40.75000, -73.99), row("1", 40.75000 + 100 * FT, -73.99)])
    new = to_gdf([row("1", 40.75000 + 60 * FT, -73.99), row("1", 40.75000 + 160 * FT, -73.99)])
    changes, _ = detect_changes(old, new, tolerance_ft=1)
    assert sorted(changes.distance_ft.round().tolist()) == [60.0, 60.0]
