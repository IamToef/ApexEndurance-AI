"""Exclusion rules of spec 2.3 section 3.3 on SYNTHETIC tables. Never reads data/."""

import runpy

import pandas as pd
import pytest
from conftest import make_laps

from apex.config import ROOT
from apex.processing.normalize import classify_laps, validate_laps

check = runpy.run_path(str(ROOT / "scripts" / "check_events.py"))["check"]

CARS = ["1", "2", "3", "4"]
N_LAPS = 95  # 4 x 95 = 380 laps, so 19 laps are exactly 5%


def tables() -> dict[str, pd.DataFrame]:
    rows = [r for c in CARS for r in make_laps(c, [100.0] * N_LAPS)]
    return {
        "session": pd.DataFrame([{"event_key": "ev", "year": 2024, "event": "X", "session_id": 1,
                                  "classes": "LMGT3"}]),
        "entries": pd.DataFrame([{"car_number": c, "car_class": "LMGT3", "vehicle": "V",
                                  "team": "T"} for c in CARS]
                                + [{"car_number": "9", "car_class": "HYPERCAR", "vehicle": "P",
                                    "team": "F"}]),
        # The other class must not count towards the expected laps.
        "results": pd.DataFrame([{"car_number": c, "laps_completed": N_LAPS} for c in CARS]
                                + [{"car_number": "9", "laps_completed": 500}]),
        "laps": classify_laps(validate_laps(rows, []), []),
        "quality": pd.DataFrame(columns=["car_number", "lap_number", "check", "severity", "detail"]),
    }


def run(tmp_path, t) -> dict:
    gen = tmp_path / "ev" / "gen-1"
    gen.mkdir(parents=True, exist_ok=True)
    for name in ["session", "entries", "drivers", "results", "laps", "race_control",
                 "source_stints", "quality"]:  # published_dir wants all of them
        t.get(name, pd.DataFrame()).to_parquet(gen / f"{name}.parquet", index=False)
    (tmp_path / "ev" / "CURRENT").write_text("gen-1", "utf-8")
    return check(tmp_path / "ev")


def rules(result) -> list[str]:
    return [reason.split(":")[0] for reason in result["reasons"]]


def issues(pairs, severity="warning", check="x"):
    return pd.DataFrame([{"car_number": c, "lap_number": n, "check": check, "severity": severity,
                          "detail": ""} for c, n in pairs])


def test_clean_event_passes(tmp_path):
    result = run(tmp_path, tables())
    assert result["reasons"] == []
    assert (result["laps"], result["laps_completed"]) == (380, 380)


def test_rule_1_no_published_data(tmp_path):
    assert rules(check(tmp_path / "missing")) == ["1"]


def test_rule_1_invalid_samples(tmp_path):
    t = tables()
    t["laps"].loc[5, "lap_time_s"] = -1.0
    result = run(tmp_path, t)
    assert rules(result) == ["1"]
    assert "targets missing" in result["reasons"][0]


def test_rule_2_more_than_two_cars_with_errors(tmp_path):
    t = tables()
    two = issues([("1", None), ("1", None), ("2", None)], "error")
    focus = issues([(None, None)], "error", "no_focus_cars")
    t["quality"] = pd.concat([two, focus, issues([("3", None)], "warning")], ignore_index=True)
    assert rules(run(tmp_path, t)) == []
    t["quality"] = issues([("1", None), ("2", None), ("3", None)], "error")
    assert rules(run(tmp_path, t)) == ["2"]


def test_rule_3_fewer_than_95_percent_of_completed_laps(tmp_path):
    t = tables()
    t["results"].loc[0, "laps_completed"] = N_LAPS + 20  # 380 of 400 = 95%
    assert rules(run(tmp_path, t)) == []
    t["results"].loc[0, "laps_completed"] = N_LAPS + 21
    assert rules(run(tmp_path, t)) == ["3"]


def test_rule_3_no_laps_at_all(tmp_path):
    t = tables()
    t["laps"] = classify_laps(validate_laps([], []), [])
    assert rules(run(tmp_path, t)) == ["3"]


def test_rule_4_more_than_5_percent_flagged_laps(tmp_path):
    t = tables()
    pairs = [("1", n) for n in range(1, 20)]
    ignored = [issues([("2", n) for n in range(1, 30)], "info"),
               issues([("3", None)] * 30), issues(pairs, "error")]  # same laps count once
    t["quality"] = pd.concat([issues(pairs), *ignored], ignore_index=True)
    assert rules(run(tmp_path, t)) == []
    t["quality"] = issues([*pairs, ("1", 20)])
    assert rules(run(tmp_path, t)) == ["4"]


def blank(laps, column, value, n, start):
    laps.loc[start:start + n - 1, column] = value


@pytest.mark.parametrize(("column", "value"), [
    ("lap_type", "unknown_context"), ("flag_at_fl", None), ("lap_time_s", float("nan"))])
def test_rule_5_each_share_above_5_percent(tmp_path, column, value):
    t = tables()
    blank(t["laps"], column, value, 20, 100)
    assert rules(run(tmp_path, t)) == ["5"]


def test_rule_5_shares_are_judged_separately(tmp_path):
    t = tables()
    for start, (column, value) in zip((10, 100, 200), [
            ("lap_type", "unknown_context"), ("flag_at_fl", None),
            ("lap_time_s", float("nan"))]):
        blank(t["laps"], column, value, 19, start)
    assert rules(run(tmp_path, t)) == []
