"""Phase 2.1 sample builder: target/feature definition and point-in-time safety. Synthetic data."""

import random

import pandas as pd
import pytest
from conftest import CAR1, CAR2, make_laps

from apex.config import PROCESSED_DIR
from apex.ml.dataset import FEATURE_COLUMNS, build_samples, validate_samples
from apex.processing.normalize import LAP_FIELDS, classify_laps, published_dir, validate_laps

ENTRIES = pd.DataFrame([
    {"car_number": "1", "car_class": "LMGT3", "team": "TF Sport", "vehicle": "Corvette"},
    {"car_number": "2", "car_class": "LMGT3", "team": "Rival", "vehicle": "Other"}])


def session(key="e1", sid=1):
    return pd.DataFrame([{"event_key": key, "year": 2025, "event": "SPA", "session_id": sid,
                          "session_at": "2025-05-10 14:00:00+00"}])


def samples(rows, key="e1", sid=1, quality=None):
    laps = classify_laps(validate_laps([dict(r) for r in rows], []), [])
    return build_samples(laps, ENTRIES, session(key, sid), quality)


def at(df, lap, car="1"):
    return df[(df.car_number == car) & (df.lap_number == lap)].iloc[0]


def test_one_sample_per_lap_after_the_first_and_no_validation_errors():
    s = samples(CAR1 + CAR2)
    assert len(s) == 18 and validate_samples(s) == []
    assert s.sample_id.iloc[0] == "e1|1|1|2"


def test_target_is_lap_n_and_features_come_from_lap_n_minus_1():
    s = samples(CAR1)
    times = {r["lap_number"]: r["lap_time_s"] for r in CAR1}
    for r in s.itertuples():
        assert r.target_lap_time_s == times[r.lap_number]
        assert r.last_lap_s == times[r.lap_number - 1]
    # Prediction time = end of lap n-1, i.e. sum of laps 1..n-1.
    assert at(s, 4).prediction_elapsed_s == pytest.approx(130 + 100 + 110)


def test_pit_and_caution_laps_are_not_eval_targets_nor_green_history():
    # CAR1: in-lap 5, out-lap 6, FCY on 8, 9 = after caution, 1 = start.
    s = samples(CAR1)
    elig = dict(zip(s.lap_number, s.eval_eligible))
    assert [n for n, e in elig.items() if not e] == [5, 6, 8, 9]
    assert at(s, 10).green_laps_so_far == 4  # laps 2, 3, 4, 7 (start/in/out/FCY/after excluded)
    assert at(s, 9).caution_laps_so_far == 1 and at(s, 9).laps_since_caution == 1
    assert at(s, 10).laps_since_caution == 2


def test_stint_position_and_driver_after_a_stop():
    s = samples(CAR1)
    assert (at(s, 5).stint_number, at(s, 5).lap_in_stint) == (1, 5)
    assert (at(s, 6).stint_number, at(s, 6).lap_in_stint) == (2, 1)
    assert (at(s, 7).stint_number, at(s, 7).lap_in_stint) == (2, 2)
    assert at(s, 7).driver_key == "bob bravo" and at(s, 5).driver_key == "ann alpha"
    assert at(s, 7).green_stint_laps == 0 and at(s, 8).green_stint_laps == 1


def test_missing_lap_drops_the_sample_after_the_gap_but_keeps_stint_offsets():
    rows = [r for r in CAR1 if r["lap_number"] != 6]  # out-lap missing
    s = samples(rows)
    assert 6 not in set(s.lap_number) and 7 not in set(s.lap_number)  # 7: lap 6 state unknown
    assert (at(s, 8).stint_number, at(s, 8).lap_in_stint) == (2, 3)


def test_missing_lap_time_is_never_a_target_and_is_nan_as_a_feature():
    rows = [dict(r) for r in CAR2]
    rows[3]["lap_time_s"] = None  # lap 4
    s = samples(rows)
    assert 4 not in set(s.lap_number)
    assert pd.isna(at(s, 5, "2").last_lap_s)
    assert validate_samples(s) == []


def test_quality_issue_on_target_lap_makes_it_ineligible():
    q = pd.DataFrame([{"car_number": "2", "lap_number": 5, "check": "x", "severity": "warning",
                       "detail": ""}])
    s = samples(CAR2, quality=q)
    assert not at(s, 5, "2").eval_eligible and at(s, 5, "2").target_quality_issue
    assert at(s, 6, "2").eval_eligible


def test_events_are_isolated_even_with_the_same_car_numbers():
    a, b = samples(CAR1, "e1", 1), samples(make_laps("1", [200] * 10), "e2", 2)
    both = pd.concat([a, b], ignore_index=True)
    assert validate_samples(both) == []
    assert at(b, 5).green_car_median_s == 200  # nothing from e1 leaks into e2
    assert at(a, 5).equals(samples(CAR1, "e1", 1).pipe(at, 5))


def test_validation_catches_duplicates_disorder_and_mixed_sessions():
    s = samples(CAR1)
    assert any("duplicate" in e for e in validate_samples(pd.concat([s, s])))
    assert any("lap order" in e for e in validate_samples(s.iloc[::-1]))
    mixed = s.copy()
    mixed.loc[0, "session_id"] = 2
    assert validate_samples(mixed)
    bad = s.copy()
    bad.loc[0, "target_lap_time_s"] = 0
    assert any("targets" in e for e in validate_samples(bad))


def mutate_future(rows, k, seed):
    """Change every observation of laps >= k (incl. the target lap k): times, flags, pit, drivers."""
    rnd, out = random.Random(seed), []
    for r in rows:
        r = dict(r)
        if r["lap_number"] >= k:
            r["lap_time_s"] = rnd.uniform(50, 400)
            r["flag_at_fl"] = rnd.choice(["GF", "FCY", "Other"])
            r["crossing_finish_in_pit"] = rnd.random() < 0.3
            r["driver_name"] = rnd.choice(["Zed ZULU", "Ann ALPHA"])
            r["s1_s"] = r["s2_s"] = r["s3_s"] = r["lap_time_s"] / 3
        out.append(r)
    return out


def assert_no_leakage(rows, cut_points, seeds=range(3)):
    base = samples(rows)
    for k in cut_points:
        for seed in seeds:
            changed = samples(mutate_future(rows, k, seed))
            cols = ["sample_id", *FEATURE_COLUMNS]
            # A sample for lap <= k is issued at the end of lap <= k-1, before anything mutated.
            before = base[base.lap_number <= k][cols].reset_index(drop=True)
            after = changed[changed.lap_number <= k][cols].reset_index(drop=True)
            pd.testing.assert_frame_equal(before, after)


def test_leakage_audit_future_changes_never_alter_earlier_features():
    assert_no_leakage(CAR1 + CAR2, cut_points=range(2, 10))


def test_leakage_audit_on_real_published_data():
    gen = published_dir(PROCESSED_DIR / "wec_2025_spa_race")
    if gen is None:
        pytest.skip("real Spa 2025 data not ingested")
    laps = pd.read_parquet(gen / "laps.parquet")
    laps = laps[laps.car_number.isin(["33", "81"])]
    rows = laps[LAP_FIELDS].astype(object).where(laps[LAP_FIELDS].notna(), None).to_dict("records")
    assert_no_leakage(rows, cut_points=[20, 21, 50, 100], seeds=[0])


# --- Phase 2.1 review fixes -------------------------------------------------------------------

def suspended(car, times, stop_after, stop_s=7200, start_tod=14 * 3600):
    """Laps where the race clock (elapsed) skips a suspension but the wall clock does not."""
    rows = make_laps(car, times, start_tod=start_tod)
    for r in rows:
        if r["lap_number"] > stop_after:
            h, m, s = r["hour_raw"].split(":")
            t = int(h) * 3600 + int(m) * 60 + float(s) + stop_s
            r["hour_raw"] = f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"
    return rows


def test_replay_follows_wall_clock_across_a_suspension_not_elapsed_time():
    """Review #1 (seen at WEC 2024 Spa, #91 lap 90 vs #777 lap 89): car 1 ends lap 6 after the
    restart at elapsed 595 s; car 2 ended lap 4 before the stop at elapsed 600 s."""
    rows = (suspended("1", [100] * 5 + [95] + [100] * 4, stop_after=5)
            + suspended("2", [150] * 10, stop_after=4))
    s = samples(rows)
    assert validate_samples(s) == [] and s.replay_seq.notna().all()
    order = s.sort_values("replay_seq")
    assert order.prediction_time_of_day_s.is_monotonic_increasing
    by_elapsed = s.sort_values(["prediction_elapsed_s", "car_number"])
    assert not by_elapsed.prediction_time_of_day_s.is_monotonic_increasing  # the reported bug
    # Every crossing before the stop is replayed before any crossing after it.
    before = (s.car_number.eq("1") & s.lap_number.le(6)) | (s.car_number.eq("2") & s.lap_number.le(5))
    assert s[before].replay_seq.max() < s[~before].replay_seq.min()


def test_replay_position_is_withheld_when_the_clock_is_missing_or_ambiguous():
    rows = [dict(r) for r in CAR1 + CAR2]
    rows[3]["hour_raw"] = None  # car 1 lap 4: no clock -> sample for lap 5 has no position
    s = samples(rows)
    assert pd.isna(at(s, 5).replay_seq) and at(s, 6).replay_seq is not pd.NA
    back = [dict(r) for r in CAR2]
    back[5]["hour_raw"] = back[3]["hour_raw"]  # clock goes back -> whole car unordered
    s = samples(CAR1 + back)
    assert s[s.car_number == "2"].replay_seq.isna().all() and s[s.car_number == "1"].replay_seq.notna().all()
    far = make_laps("2", [100] * 10, start_tod=20 * 3600)  # starts 6 h after car 1: ambiguous
    assert samples(CAR1 + far).replay_seq.isna().all()


def test_validation_rejects_a_replay_order_that_contradicts_the_clock():
    s = samples(CAR1 + CAR2)
    s["replay_seq"] = s.replay_seq.iloc[::-1].to_numpy()
    assert any("replay_seq" in e for e in validate_samples(s))


def test_validation_rejects_one_session_under_two_event_keys():
    """Review #5 (sample level)."""
    a, b = samples(CAR1, "e1", 7), samples(CAR1, "alias", 7)
    assert any("several event keys" in e for e in validate_samples(pd.concat([a, b])))
