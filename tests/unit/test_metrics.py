import pandas as pd
import pytest
from conftest import CAR1, CAR2, make_laps

from apex.analytics import metrics as m
from apex.processing.normalize import classify_laps, validate_laps

ENTRIES = pd.DataFrame([
    {"car_number": "1", "car_class": "LMGT3", "team": "A", "vehicle": "V", "is_focus": True},
    {"car_number": "2", "car_class": "LMGT3", "team": "B", "vehicle": "V", "is_focus": False},
])


def laps(rows=CAR1 + CAR2):
    issues = []
    return classify_laps(validate_laps(rows, issues), issues)


def test_car_pace_is_reproducible():
    p = m.car_pace(laps(), ENTRIES).set_index("car_number")
    assert p.loc["1", "clean_laps"] == 4 and p.loc["1", "median_s"] == 100
    assert p.loc["2", "clean_laps"] == 9 and p.loc["2", "median_s"] == 101
    assert p.loc["1", "class_rank"] == 1 and p.loc["2", "gap_to_class_best_median_s"] == 1
    assert p.loc["1", "std_s"] == 0
    pd.testing.assert_frame_equal(m.car_pace(laps(), ENTRIES), m.car_pace(laps(), ENTRIES))


def test_driver_pace_splits_shared_car():
    d = m.driver_pace(laps(CAR1)).set_index("driver_name")
    assert d.loc["Ann ALPHA", "clean_laps"] == 2 and d.loc["Bob BRAVO", "clean_laps"] == 2
    assert d.loc["Ann ALPHA", "total_laps"] == 5


def test_stints_table():
    s = m.stints(laps(CAR1))
    assert s[["start_lap", "end_lap", "laps"]].values.tolist() == [[1, 5, 5], [6, 10, 5]]
    assert s.ended_with_pit_entry.tolist() == [True, False]
    assert s.caution_laps.tolist() == [0, 1]


def test_pit_stop_estimate():
    p = m.pit_stops(laps(CAR1)).iloc[0]
    assert p.in_lap == 5 and p.driver_change and not p.under_caution and not p.back_to_back
    assert p.pit_loss_est_s == 120 + 130 - 2 * 100


def test_back_to_back_and_unknown_driver():
    rows = make_laps("4", [100, 100, 150, 160, 140, 100, 100], pit_in={3, 4})
    rows[3]["driver_name"] = None
    p = m.pit_stops(laps(rows)).set_index("in_lap")
    assert p.back_to_back[3] and not p.back_to_back[4]
    assert pd.isna(p.driver_change[3])  # missing name: change unknown, not assumed False


def test_retired_car_last_in_lap():
    rows = make_laps("5", [100, 100, 100, 150], pit_in={4})
    p = m.pit_stops(laps(rows)).iloc[0]
    assert not p.returned_to_track and pd.isna(p.pit_loss_est_s)


# --- Finding #1: no pit entries ------------------------------------------------------------

def test_no_pit_entries_keeps_schema_and_chart_renders():
    from apex.visualization import charts
    stops = m.pit_stops(laps(make_laps("7", [100] * 4)))
    assert stops.empty and list(stops.columns) == m.PIT_COLUMNS
    fig = charts.pit_loss(stops)
    assert "No pit entries" in fig.layout.annotations[0].text


def test_retired_after_in_lap_chart_renders():
    from apex.visualization import charts
    stops = m.pit_stops(laps(make_laps("5", [100, 100, 100, 150], pit_in={4})))
    assert len(stops) == 1 and not stops.returned_to_track[0]
    charts.pit_loss(stops)  # only entry has no estimate -> empty state, no crash


# --- Finding #2: no clean laps ------------------------------------------------------------

ENTRIES7 = pd.DataFrame([
    {"car_number": "7", "car_class": "LMGT3", "team": "A", "vehicle": "V", "is_focus": True},
    {"car_number": "2", "car_class": "LMGT3", "team": "B", "vehicle": "V", "is_focus": False},
])


def test_pace_with_no_clean_laps_anywhere():
    one_lap = laps(make_laps("7", [100]))  # start lap only
    p = m.car_pace(one_lap, ENTRIES7)
    assert p.car_number.tolist() == ["7"] and p.clean_laps[0] == 0
    assert pd.isna(p.median_s[0]) and pd.isna(p.class_rank[0])
    d = m.driver_pace(one_lap)
    assert d.clean_laps.tolist() == [0] and d.total_laps.tolist() == [1]


def test_all_caution_race():
    rows = make_laps("7", [150] * 5, flags=dict.fromkeys(range(1, 6), "Other"))
    p = m.car_pace(laps(rows), ENTRIES7)
    assert p.clean_laps.tolist() == [0]


def test_zero_clean_participant_is_kept_beside_normal_ones():
    p = m.car_pace(laps(make_laps("7", [100]) + CAR2), ENTRIES7).set_index("car_number")
    assert set(p.index) == {"7", "2"}
    assert p.loc["7", "clean_laps"] == 0 and pd.isna(p.loc["7", "class_rank"])
    assert p.loc["2", "class_rank"] == 1 and p.loc["2", "median_s"] == 101
    d = m.driver_pace(laps(make_laps("7", [100]) + CAR2)).set_index("car_number")
    assert d.loc["7", "clean_laps"] == 0 and d.loc["7", "total_laps"] == 1


def test_charts_with_no_clean_laps():
    from apex.visualization import charts
    one_lap = laps(make_laps("7", [100]))
    assert charts.pace_box(one_lap, ENTRIES7, ["7"]).layout.annotations
    assert charts.driver_box(one_lap, ["7"]).layout.annotations


# --- Finding #4: missing out-lap in stint and pit tables ----------------------------------

def test_stint_and_pit_tables_with_missing_out_lap():
    from apex.visualization import charts
    rows = [r for r in CAR1 if r["lap_number"] != 6]
    lp = laps(rows)
    s = m.stints(lp)
    assert s[["start_lap", "end_lap", "span_laps", "laps", "missing_laps"]].values.tolist() == [
        [1, 5, 5, 5, 0], [6, 10, 5, 4, 1]]
    p = m.pit_stops(lp).iloc[0]
    assert p.in_lap == 5 and p.returned_to_track and not p.out_lap_observed
    assert pd.isna(p.pit_loss_est_s) and pd.isna(p.driver_change) and pd.isna(p.back_to_back)
    fig = charts.stint_timeline(s, pd.DataFrame(columns=["car_number", "full_name", "slot"]))
    assert fig.layout.yaxis.type == "category"  # else Plotly places "#33" at 33 on a number axis
    assert [(b.base[0], b.x[0]) for b in fig.data] == [(0, 5), (5, 5)]  # lap spans, no compression


def test_metrics_on_empty_laps_keep_schema():
    empty = laps([])
    assert list(m.stints(empty).columns) == m.STINT_COLUMNS
    assert list(m.pit_stops(empty).columns) == m.PIT_COLUMNS
    assert m.car_pace(empty, ENTRIES7).empty and m.driver_pace(empty).empty


# --- Remaining #2: nonempty laps whose lap times are all null ------------------------------

def null_time_laps(bad=None):
    rows = make_laps("7", [100] * 4, pit_in={2})
    for r in rows:
        r["lap_time_s"] = bad
    return laps(rows)


@pytest.mark.parametrize("bad", [None, True, float("inf"), "100"])
def test_all_null_or_invalid_lap_times_give_null_metrics(bad):
    lp = null_time_laps(bad)
    assert lp.lap_time_s.dtype == float and lp.lap_time_s.isna().all()
    p = m.car_pace(lp, ENTRIES7).iloc[0]
    assert p.clean_laps == 0 and p.total_laps == 4
    assert pd.isna(p.median_s) and pd.isna(p.iqr_s) and pd.isna(p.class_rank)
    d = m.driver_pace(lp).iloc[0]
    assert d.clean_laps == 0 and pd.isna(d.median_s)
    s = m.pit_stops(lp).iloc[0]
    assert s.in_lap == 2 and pd.isna(s.in_lap_s) and pd.isna(s.pit_loss_est_s)
    st = m.stints(lp)
    assert st.median_clean_s.isna().all() and st.pace_trend_s_per_lap_uncontrolled.isna().all()


def test_object_typed_null_times_from_storage_are_handled():
    """Simulates a table read back with an object/null-typed lap_time_s column."""
    lp = null_time_laps().assign(lap_time_s=pd.Series([None] * 4, dtype=object))
    assert m.car_pace(lp, ENTRIES7).clean_laps.tolist() == [0]
    assert m.driver_pace(lp).clean_laps.tolist() == [0]
    assert pd.isna(m.pit_stops(lp).pit_loss_est_s[0])


def test_null_times_mixed_with_normal_car():
    rows = make_laps("7", [100] * 4)
    for r in rows:
        r["lap_time_s"] = None
    p = m.car_pace(laps(rows + CAR2), ENTRIES7).set_index("car_number")
    assert p.loc["2", "median_s"] == 101 and p.loc["2", "class_rank"] == 1
    assert p.loc["7", "clean_laps"] == 0 and pd.isna(p.loc["7", "class_rank"])


def test_charts_with_all_null_lap_times():
    from apex.visualization import charts
    lp = null_time_laps()
    charts.lap_evolution(lp, "7", 160)
    charts.lap_evolution(lp, "7")
    assert charts.pace_box(lp, ENTRIES7, ["7"]).layout.annotations
    assert charts.driver_box(lp, ["7"]).layout.annotations
    assert charts.pit_loss(m.pit_stops(lp)).layout.annotations


# --- Remaining #5: unknown pit status after an observed entry -----------------------------

def unknown_after_entry():
    rows = make_laps("7", [100] * 8, pit_in={3})
    rows[3]["crossing_finish_in_pit"] = None  # lap 4, the out-lap: pit status unknown
    return laps(rows)


def test_unknown_out_lap_pit_status_is_not_back_to_back_false():
    s = m.pit_stops(unknown_after_entry())
    assert len(s) == 1 and s.in_lap[0] == 3  # the unknown lap is not invented as an entry
    assert pd.isna(s.back_to_back[0])
    assert s.back_to_back.dtype == "boolean"


def test_known_out_lap_pit_status_stays_definite():
    s = m.pit_stops(laps(make_laps("4", [100] * 7, pit_in={3, 4}))).set_index("in_lap")
    assert s.back_to_back.tolist() == [True, False]  # definite when pit status is known


def test_stint_ending_on_unknown_pit_status_is_unknown():
    rows = make_laps("7", [100] * 5)
    rows[4]["crossing_finish_in_pit"] = None  # last lap of the only stint
    st = m.stints(laps(rows))
    assert pd.isna(st.ended_with_pit_entry[0])
    assert m.stints(laps(CAR1)).ended_with_pit_entry.tolist() == [True, False]  # normal case


def test_pit_chart_labels_unknown_out_lap_status():
    from apex.visualization import charts
    fig = charts.pit_loss(m.pit_stops(unknown_after_entry()))
    names = {t.name for t in fig.data}
    assert any("out-lap pit status unknown" in n for n in names), names
    assert not any(n.startswith("green") for n in names)
