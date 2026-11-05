"""Point-in-time samples for next-lap time prediction (Phase 2.1).

One sample = one car at the moment it crosses the line to finish lap n-1. The target is the
time of lap n. Features are computed by `features_at(history)`, which only ever receives laps
1..n-1, so a later lap cannot change an earlier sample (see the leakage audit test).

Forecast is conditional: "lap time of lap n, if lap n is a normal green racing lap". Whether it
was one is only known afterwards, so that is stored in `eval_eligible` (sample selection for
evaluation), never in a feature.

Phase 1 columns used for history are only those decided by a lap and the lap before it
(`lap_type`, `track_status`, `is_in_lap`). `is_clean_lap` / `is_slow_unexplained` use the
whole-race median and are never read here, except `target_slow_retrospective`.
"""

from statistics import mean, median

import pandas as pd

from apex.processing.normalize import norm_name

ID_COLUMNS = ["sample_id", "event_key", "year", "circuit", "session_id", "car_number",
              "car_class", "vehicle", "team", "lap_number", "replay_seq"]
FEATURE_COLUMNS = [
    "driver_key", "driver_id", "stint_number", "lap_in_stint",
    "last_lap_s", "last_lap_type", "last_track_status",
    "green_laps_so_far", "green_last3_median_s", "green_last3_mean_s", "green_last5_median_s",
    "green_last5_mean_s", "green_car_median_s", "green_driver_median_s", "green_driver_laps",
    "green_stint_median_s", "green_stint_best_s", "green_stint_laps",
    "caution_laps_so_far", "laps_since_caution", "prediction_elapsed_s", "prediction_time_of_day_s",
]
TARGET_COLUMNS = ["target_lap_time_s", "target_lap_type", "target_quality_issue",
                  "target_slow_retrospective", "eval_eligible"]
COLUMNS = ID_COLUMNS + FEATURE_COLUMNS + TARGET_COLUMNS


driver_key = norm_name  # same normalization as Phase 1 driver matching and dedup


def _num(v) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def features_at(history: list[dict]) -> dict:
    """Features for the lap after history[-1]. history = laps 1..n-1 of one car, in order."""
    last = history[-1]
    in_laps = [h["lap_number"] for h in history if h["is_in_lap"]]
    stint_start = in_laps[-1] + 1 if in_laps else 1
    green = [h for h in history if h["lap_type"] == "green" and _num(h["lap_time_s"]) is not None]
    times = [h["lap_time_s"] for h in green]
    drv = driver_key(last["driver_name"])
    drv_times = [h["lap_time_s"] for h in green if driver_key(h["driver_name"]) == drv]
    stint_times = [h["lap_time_s"] for h in green if h["lap_number"] >= stint_start]
    cautions = [h["lap_number"] for h in history if h["track_status"] != "green"]
    return {
        # Driver of lap n-1. Drivers only change in the pit, i.e. never before an eligible lap.
        "driver_key": drv,
        "driver_id": _num(last.get("driver_id")),
        "stint_number": 1 + len(in_laps),
        "lap_in_stint": last["lap_number"] + 1 - stint_start + 1,
        "last_lap_s": _num(last["lap_time_s"]),
        "last_lap_type": last["lap_type"],
        "last_track_status": last["track_status"],
        "green_laps_so_far": len(times),
        "green_last3_median_s": median(times[-3:]) if times else None,
        "green_last3_mean_s": mean(times[-3:]) if times else None,
        "green_last5_median_s": median(times[-5:]) if times else None,
        "green_last5_mean_s": mean(times[-5:]) if times else None,
        "green_car_median_s": median(times) if times else None,
        "green_driver_median_s": median(drv_times) if drv_times else None,
        "green_driver_laps": len(drv_times),
        "green_stint_median_s": median(stint_times) if stint_times else None,
        "green_stint_best_s": min(stint_times) if stint_times else None,
        "green_stint_laps": len(stint_times),
        "caution_laps_so_far": len(cautions),
        "laps_since_caution": last["lap_number"] + 1 - cautions[-1] if cautions else None,
        "prediction_elapsed_s": _num(last["race_elapsed_s"]),
        "prediction_time_of_day_s": _num(last["time_of_day_s"]),
    }


def build_samples(laps: pd.DataFrame, entries: pd.DataFrame, session: pd.DataFrame,
                  quality: pd.DataFrame | None = None) -> pd.DataFrame:
    """Samples for one event from its Phase 1 tables (laps must come from classify_laps)."""
    s = session.iloc[0]
    flagged = set()
    if quality is not None and len(quality):
        q = quality[quality.severity.isin(["warning", "error"]) & quality.lap_number.notna()]
        flagged = set(zip(q.car_number, q.lap_number.astype(int)))
    ent = entries.set_index("car_number")
    rows = []
    for car, g in laps.groupby("car_number", sort=True):
        recs = g.sort_values("lap_number").to_dict("records")
        for i in range(1, len(recs)):
            prev, tgt = recs[i - 1], recs[i]
            n = int(tgt["lap_number"])
            if prev["lap_number"] != n - 1 or _num(tgt["lap_time_s"]) is None:
                continue  # data gap: state before lap n unknown; or nothing to predict
            issue = (car, n) in flagged
            rows.append({
                "sample_id": f"{s.event_key}|{s.session_id}|{car}|{n}",
                "event_key": s.event_key, "year": int(s.year), "circuit": s.event,
                "session_id": int(s.session_id), "car_number": car,
                "car_class": ent.car_class.get(car), "vehicle": ent.vehicle.get(car),
                "team": ent.team.get(car), "lap_number": n,
                **features_at(recs[:i]),
                "target_lap_time_s": float(tgt["lap_time_s"]),
                "target_lap_type": tgt["lap_type"],
                "target_quality_issue": issue,
                "target_slow_retrospective": bool(tgt.get("is_slow_unexplained", False)),
                "eval_eligible": tgt["lap_type"] == "green" and not issue,
            })
    df = pd.DataFrame(rows, columns=COLUMNS)
    # Fixed dtypes: an all-null column must not turn into `object` (stable schema across events).
    floats = [c for c in COLUMNS if c.endswith("_s")] + ["driver_id", "laps_since_caution"]
    df = df.astype({c: "float64" for c in floats})
    df["replay_seq"] = replay_seq(df)
    return df


MAX_START_SPREAD_S = 3600.0  # first crossings of all cars must fall within this window


def replay_seq(df: pd.DataFrame) -> pd.Series:
    """Race-wide replay position by wall-clock crossing time (`prediction_time_of_day_s`).

    `prediction_elapsed_s` is the source's race elapsed time, which does not advance through a
    suspension (WEC 2024 Spa: elapsed +269 s while the clock moved +7 255 s), so it cannot
    order crossings across cars. The clock can, once validated:
    - a row without a clock gets no position (<NA>);
    - a car whose clock does not strictly increase lap by lap gets no position at all;
    - if the cars' first crossings are more than MAX_START_SPREAD_S apart, the per-car
      midnight unwrapping may disagree between cars, so the whole event gets no position.
    Ties are broken by car number then lap, so the order is deterministic.
    """
    seq = pd.Series(pd.NA, index=df.index, dtype="Int64")
    clock = df.prediction_time_of_day_s
    ok = clock.notna()
    for _, g in df[ok].groupby("car_number"):
        c = g.sort_values("lap_number").prediction_time_of_day_s
        if not c.diff().dropna().gt(0).all():
            ok[g.index] = False
    starts = df[ok].groupby("car_number").prediction_time_of_day_s.min()
    if len(starts) and starts.max() - starts.min() > MAX_START_SPREAD_S:
        return seq
    order = df[ok].sort_values(["prediction_time_of_day_s", "car_number", "lap_number"]).index
    seq[order] = range(len(order))
    return seq


def validate_samples(df: pd.DataFrame) -> list[str]:
    """Problems that would make the dataset unsafe to train on. Empty list = OK."""
    errors = []
    if df.sample_id.duplicated().any():
        errors.append(f"{int(df.sample_id.duplicated().sum())} duplicate sample_id")
    if df[["event_key", "car_number", "lap_number"]].duplicated().any():
        errors.append("duplicate (event, car, lap)")
    bad = ~(df.target_lap_time_s > 0)
    if bad.any():
        errors.append(f"{int(bad.sum())} targets missing or <= 0")
    if (df.groupby("event_key").session_id.nunique() > 1).any():
        errors.append("an event_key holds more than one session")
    if (df.groupby("session_id").event_key.nunique() > 1).any():
        errors.append("one source session appears under several event keys")
    expected = (df.event_key + "|" + df.session_id.astype(str) + "|" + df.car_number + "|"
                + df.lap_number.astype(str))
    if not df.sample_id.eq(expected).all():
        errors.append("sample_id does not match its event/session/car")
    for (ev, car), g in df.groupby(["event_key", "car_number"]):
        if not g.lap_number.is_monotonic_increasing:
            errors.append(f"{ev} #{car}: samples not in lap order")
        if not g.prediction_elapsed_s.dropna().is_monotonic_increasing:
            errors.append(f"{ev} #{car}: prediction time goes back")
    if (df.lap_in_stint < 1).any() or (df.green_laps_so_far >= df.lap_number).any():
        errors.append("history counters inconsistent with lap number")
    for ev, g in df[df.replay_seq.notna()].groupby("event_key"):
        r = g.sort_values("replay_seq")
        if r.replay_seq.duplicated().any() or not r.prediction_time_of_day_s.is_monotonic_increasing:
            errors.append(f"{ev}: replay_seq does not follow the crossing clock")
        if not r.groupby("car_number").lap_number.is_monotonic_increasing.all():
            errors.append(f"{ev}: replay_seq reorders laps of a car")
    return errors
