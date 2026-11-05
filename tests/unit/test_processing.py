import copy

import pandas as pd
import pytest
from conftest import CAR1, CAR2, make_laps

from apex.processing.normalize import (
    classify_laps,
    parse_duration,
    parse_time_of_day,
    validate_laps,
)


@pytest.mark.parametrize("text,expected", [
    ("2:35.098", 155.098), ("57:30.872", 3450.872), ("1:02:22.435", 3742.435),
    ("35.1", 35.1), ("0:59.999", 59.999), ("12:00:00.000", 43200.0),
])
def test_parse_duration(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize("bad", [None, "", "abc", "1:75.000", "1:61:00", "-1:00.0", 155.0, "1::2"])
def test_parse_duration_rejects_malformed(bad):
    assert parse_duration(bad) is None


def test_parse_time_of_day():
    assert parse_time_of_day("14:03:27.255") == 50607.255
    assert parse_time_of_day("2:35.098") is None  # elapsed format, not a clock time
    assert parse_time_of_day("25:00:00") is None


def run(rows):
    issues = []
    return classify_laps(validate_laps(rows, issues), issues), pd.DataFrame(issues)


def by_lap(df, car="1"):
    return df[df.car_number == car].set_index("lap_number")


def test_clean_synthetic_race_has_no_warnings():
    laps, issues = run(CAR1 + CAR2)
    assert len(laps) == 20
    assert set(issues.check) == {"slow_unexplained"}  # only the deliberate slow lap


def test_lap_types_follow_observed_fields():
    laps, _ = run(CAR1)
    t = by_lap(laps).lap_type
    assert t[1] == "start"
    assert t[5] == "in_lap" and t[6] == "out_lap"
    assert t[8] == "caution_or_other" and t[9] == "after_caution"
    assert by_lap(laps).is_clean_lap[[2, 4, 7, 10]].all()
    assert not by_lap(laps).is_clean_lap[[1, 3, 5, 6, 8, 9]].any()


def test_long_lap_is_not_assumed_to_be_a_pit_stop():
    rows = make_laps("7", [100, 100, 300, 100, 100, 100])  # 300 s lap, no pit flag
    laps, issues = run(rows)
    lap3 = by_lap(laps, "7").loc[3]
    assert lap3.lap_type == "green" and not lap3.is_in_lap and lap3.stint_number == 1
    assert lap3.is_slow_unexplained and not lap3.is_clean_lap
    assert (issues.check == "slow_unexplained").sum() == 1


def test_stints_split_on_pit_entry():
    laps, _ = run(CAR1)
    s = by_lap(laps).stint_number
    assert s[[1, 5]].tolist() == [1, 1] and s[[6, 10]].tolist() == [2, 2]
    assert by_lap(laps).lap_in_stint[6] == 1


def test_malformed_records_are_rejected_and_logged():
    rows = copy.deepcopy(CAR2)
    rows += ["junk", {"car_number": "2", "lap_number": "11"}, {"car_number": "", "lap_number": 3},
             {"car_number": "2", "lap_number": True}]
    rows[3]["lap_time_s"] = -5
    issues = []
    df = validate_laps(rows, issues)
    assert len(df) == 10
    assert pd.isna(df.set_index("lap_number").lap_time_s[4])
    checks = [i["check"] for i in issues]
    assert checks.count("malformed_record") == 4 and checks.count("invalid_time") == 1


def test_duplicates_are_dropped_once_and_logged():
    rows = copy.deepcopy(CAR2)
    conflicting = dict(rows[4], lap_time_s=999.0)
    rows += [dict(rows[2]), conflicting]
    issues = []
    df = validate_laps(rows, issues)
    assert len(df) == 10
    assert df.set_index("lap_number").lap_time_s[5] == 101  # first kept
    assert sorted(i["severity"] for i in issues if i["check"] == "duplicate_lap") == ["info", "warning"]


def test_duplicate_differing_only_in_driver_casing_is_not_a_conflict():
    """Phase 2.1 review #2: WEC 2024 #777 serves every lap twice, 'Clément Mateu' / 'Clément MATEU'."""
    rows = copy.deepcopy(CAR2)
    casing = dict(rows[2], driver_name="  cy   CHARLIE ")
    other_driver = dict(rows[3], driver_name="Dee DELTA")  # a real identity conflict
    issues = []
    df = validate_laps(rows + [casing, other_driver], issues)
    dup = {i["lap_number"]: (i["severity"], i["detail"]) for i in issues if i["check"] == "duplicate_lap"}
    assert dup[3] == ("info", "duplicate dropped; differs only in driver-name casing/spacing")
    assert dup[4] == ("warning", "conflicting duplicate; kept first")
    assert len(df) == 10 and df.set_index("lap_number").driver_name[3] == "Cy Charlie"


def test_missing_out_lap_keeps_the_observed_pit_boundary():
    """Finding #4: in-lap 5 observed, out-lap 6 missing from the data."""
    rows = [r for r in CAR1 if r["lap_number"] != 6]
    laps, issues = run(rows)
    g = by_lap(laps)
    assert "missing_laps" in set(issues.check)
    assert g.stint_number[[1, 5]].tolist() == [1, 1]
    assert g.stint_number[[7, 10]].tolist() == [2, 2]  # not merged into stint 1
    assert g.stint_start_lap[7] == 6 and g.lap_in_stint[7] == 2  # offset from lap numbers
    assert not g.is_out_lap[7]  # lap 7 is not wrongly made the out-lap
    assert g.lap_type[7] == "unknown_context" and not g.is_clean_lap[7]  # previous lap unknown


def test_gap_inside_a_stint_does_not_compress_offsets():
    rows = [r for r in CAR2 if r["lap_number"] != 4]
    g = by_lap(run(rows)[0], "2")
    assert g.lap_in_stint[5] == 5 and g.stint_number.eq(1).all()


@pytest.mark.parametrize("bad", [True, False, float("inf"), float("-inf"), float("nan"), "101.0"])
def test_non_finite_bool_and_string_times_are_rejected(bad):
    """Finding #5: bool is an int subclass; inf/nan are floats. None may become a lap time."""
    rows = copy.deepcopy(CAR2)
    rows[2]["lap_time_s"] = bad
    rows[2]["kph"] = bad
    laps, issues = run(rows)
    lap3 = by_lap(laps, "2").loc[3]
    assert pd.isna(lap3.lap_time_s) and pd.isna(lap3.kph) and not lap3.is_clean_lap
    assert (issues.check == "invalid_time").sum() == 2


@pytest.mark.parametrize("bad", ["false", "true", 0, 1, None, "missing"])
def test_invalid_or_missing_pit_flag_is_unknown_not_a_decision(bad):
    rows = copy.deepcopy(CAR2)
    if bad == "missing":
        del rows[4]["crossing_finish_in_pit"]
    else:
        rows[4]["crossing_finish_in_pit"] = bad
    laps, issues = run(rows)
    g = by_lap(laps, "2")
    assert not g.is_in_lap.any()  # no invented pit entry
    assert pd.isna(g.crossing_finish_in_pit[5]) and not g.pit_status_known[5]
    assert g.lap_type[5] == "unknown_context" and g.lap_type[6] == "unknown_context"
    assert not g.is_clean_lap[[5, 6]].any()
    assert g.stint_number.eq(1).all()  # no stint split without an observed pit entry
    assert (issues.check == "pit_flag_unknown").sum() == 1


def test_invalid_strings_and_pit_time_become_null():
    rows = copy.deepcopy(CAR2)
    rows[2]["driver_name"] = 42
    rows[2]["flag_at_fl"] = ["GF"]
    rows[3]["pit_time_s"] = True
    rows[4]["lap_improvement"] = "yes"
    laps, issues = run(rows)
    g = by_lap(laps, "2")
    assert pd.isna(g.driver_name[3]) and g.track_status[3] == "unknown"
    assert pd.isna(g.pit_time_s[4]) and pd.isna(g.lap_improvement[5])
    assert {"invalid_field", "invalid_time"} <= set(issues.check)


def test_event_order_inconsistency_is_reported():
    rows = copy.deepcopy(CAR2)
    rows[5]["elapsed_raw"], rows[6]["elapsed_raw"] = rows[6]["elapsed_raw"], rows[5]["elapsed_raw"]
    rows[3]["hour_raw"] = "13:00:00.000"
    _, issues = run(rows)
    assert {"elapsed_inconsistent", "elapsed_not_monotonic", "time_of_day_not_monotonic"} <= set(issues.check)


def test_midnight_crossing_is_monotonic():
    rows = make_laps("3", [100] * 5, start_tod=23 * 3600 + 3500)
    laps, issues = run(rows)
    assert laps.time_of_day_s.is_monotonic_increasing
    assert "time_of_day_not_monotonic" not in set(issues.get("check", []))


def test_pit_marker_mismatch_is_reported():
    rows = copy.deepcopy(CAR1)
    rows[5]["pit_time_s"] = None  # out-lap without the source pit marker
    _, issues = run(rows)
    assert "pit_marker_mismatch" in set(issues.check)
