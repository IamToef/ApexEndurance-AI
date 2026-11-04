"""Race analytics over the normalized laps table.

All pace numbers use `is_clean_lap` only: green flag at the line, not start/in/out lap,
not the lap after a caution, not a lap with unknown context, and not an unexplained slow lap
(see processing.normalize). Cars or drivers without clean laps stay in the tables with
clean_laps = 0 and null pace.

Labels used in column names:
  *_est_*        derived estimate, see docstring for the method
  *_uncontrolled observed trend with no correction for fuel load, traffic, track evolution
                 or driver changes; NOT a tyre-degradation measurement.
"""

import numpy as np
import pandas as pd

PACE_COLUMNS = ["clean_laps", "best_s", "median_s", "mean_s", "std_s", "iqr_s", "cv_pct"]
STINT_COLUMNS = ["car_number", "stint_number", "start_lap", "end_lap", "span_laps", "laps",
                 "missing_laps", "clean_laps", "caution_laps", "drivers", "ended_with_pit_entry",
                 "median_clean_s", "pace_trend_s_per_lap_uncontrolled"]
PIT_COLUMNS = ["car_number", "in_lap", "driver_in", "driver_out", "driver_change", "back_to_back",
               "in_lap_s", "out_lap_s", "out_lap_observed", "under_caution", "returned_to_track",
               "pit_loss_est_s"]


def _lap_times(laps: pd.DataFrame) -> pd.Series:
    """lap_time_s as float, nulls as NaN. A column read back with only nulls can be object or
    null-typed, which breaks statistics and arithmetic."""
    return pd.to_numeric(laps.lap_time_s, errors="coerce").astype(float)


def _pit_entry_status(lap: pd.Series):
    """Is this lap a pit entry? True if observed, <NA> if its pit status is unknown, else False."""
    if bool(lap["is_in_lap"]):
        return True
    return pd.NA if not bool(lap["pit_status_known"]) else False


def _pace_table(laps: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Pace stats of clean laps for every group that has any lap (clean or not)."""
    if laps.empty:
        return pd.DataFrame(columns=[*keys, *PACE_COLUMNS, "total_laps"])
    t = _lap_times(laps).where(laps.is_clean_lap.astype(bool))  # NaN for non-clean laps
    g = t.groupby([laps[k] for k in keys], dropna=False)
    out = pd.DataFrame({
        "clean_laps": g.count(),
        "best_s": g.min(),
        "median_s": g.median(),
        "mean_s": g.mean(),
        "std_s": g.std(),
        "iqr_s": g.quantile(0.75) - g.quantile(0.25),
        "total_laps": g.size(),
    })
    out["cv_pct"] = 100 * out.std_s / out.mean_s
    return out.reset_index()[[*keys, *PACE_COLUMNS, "total_laps"]]


def car_pace(laps: pd.DataFrame, entries: pd.DataFrame) -> pd.DataFrame:
    """Green-flag pace and consistency per car with lap data, ranked within class by median
    clean lap. Cars without clean laps have a null rank."""
    out = entries.merge(_pace_table(laps, ["car_number"]), on="car_number")
    out["class_rank"] = out.groupby("car_class").median_s.rank(method="min").astype("Int64")
    best = out.groupby("car_class").median_s.transform("min")
    out["gap_to_class_best_median_s"] = out.median_s - best
    return out.sort_values(["car_class", "class_rank"], na_position="last").reset_index(drop=True)


def driver_pace(laps: pd.DataFrame) -> pd.DataFrame:
    out = _pace_table(laps, ["car_number", "driver_name"])
    return out.sort_values(["car_number", "median_s"], na_position="last").reset_index(drop=True)


def stints(laps: pd.DataFrame) -> pd.DataFrame:
    """Pit-to-pit stints. A stint starts on the lap after an observed in-lap.

    start_lap/end_lap/span_laps come from lap numbers; `laps` counts laps present in the data
    and `missing_laps` the gaps inside the span.
    """
    rows = []
    laps = laps.assign(lap_time_s=_lap_times(laps)) if not laps.empty else laps
    for (car, n), g in laps.groupby(["car_number", "stint_number"]):
        clean = g[g.is_clean_lap.astype(bool) & g.lap_time_s.notna()]
        slope = (np.polyfit(clean.lap_in_stint, clean.lap_time_s, 1)[0]
                 if len(clean) >= 5 else np.nan)
        start, end = int(g.stint_start_lap.iloc[0]), int(g.lap_number.max())
        rows.append({
            "car_number": car, "stint_number": n,
            "start_lap": start, "end_lap": end, "span_laps": end - start + 1,
            "laps": len(g), "missing_laps": end - start + 1 - len(g),
            "clean_laps": len(clean),
            "caution_laps": int(g.track_status.ne("green").sum()),
            "drivers": " / ".join(g.driver_name.dropna().unique()),
            "ended_with_pit_entry": _pit_entry_status(g.iloc[-1]),
            "median_clean_s": clean.lap_time_s.median(),
            "pace_trend_s_per_lap_uncontrolled": slope,
        })
    out = pd.DataFrame(rows, columns=STINT_COLUMNS)
    out["ended_with_pit_entry"] = out.ended_with_pit_entry.astype("boolean")
    return out


def pit_stops(laps: pd.DataFrame) -> pd.DataFrame:
    """One row per observed pit entry (in-lap).

    pit_loss_est_s = in-lap + out-lap - 2 x the car's median clean lap. It bundles pit-lane
    travel, stationary time and in/out-lap driving; under caution it is not comparable.
    If the out-lap is missing from the data, out-lap fields and the estimate are null and
    driver_change / back_to_back / under_caution are unknown (<NA>) unless already decided by
    the in-lap. back_to_back is <NA> when the out-lap's own pit status is unknown: a second
    entry is then neither observed nor ruled out. Null lap times give a null estimate.
    The source's pit_time_s is not used (whole-minute values, see quality log).
    """
    rows = []
    laps = laps.assign(lap_time_s=_lap_times(laps)) if not laps.empty else laps
    for car, g in laps.groupby("car_number"):
        g = g.set_index("lap_number")
        ref = g.loc[g.is_clean_lap.astype(bool), "lap_time_s"].median()
        for lap in g.index[g.is_in_lap.astype(bool)]:
            nxt = g.loc[lap + 1] if lap + 1 in g.index else None
            d_in = g.at[lap, "driver_name"]
            in_caution = g.at[lap, "track_status"] != "green"
            if nxt is None:
                d_out = out_t = None
                change = back = pd.NA
                caution = True if in_caution else pd.NA
            else:
                d_out, out_t = nxt["driver_name"], nxt["lap_time_s"]
                change = (d_out != d_in) if pd.notna(d_out) and pd.notna(d_in) else pd.NA
                back = _pit_entry_status(nxt)  # out-lap is itself an in-lap (or unknown)
                caution = in_caution or nxt["track_status"] != "green"
            in_t = g.at[lap, "lap_time_s"]
            rows.append({
                "car_number": car, "in_lap": lap, "driver_in": d_in, "driver_out": d_out,
                "driver_change": change, "back_to_back": back,
                "in_lap_s": in_t, "out_lap_s": out_t, "out_lap_observed": nxt is not None,
                "under_caution": caution,
                "returned_to_track": bool((g.index > lap).any()),
                "pit_loss_est_s": (in_t + out_t - 2 * ref) if nxt is not None else np.nan,
            })
    out = pd.DataFrame(rows, columns=PIT_COLUMNS)
    for c in ["driver_change", "back_to_back", "under_caution"]:
        out[c] = out[c].astype("boolean")
    for c in ["in_lap_s", "out_lap_s", "pit_loss_est_s"]:
        out[c] = out[c].astype(float)
    return out


def lap_type_summary(laps: pd.DataFrame) -> pd.DataFrame:
    """Per car: laps by type and how many feed the pace metrics."""
    t = pd.crosstab(laps.car_number, laps.lap_type)
    t["slow_unexplained"] = laps.groupby("car_number").is_slow_unexplained.sum()
    t["clean"] = laps.groupby("car_number").is_clean_lap.sum()
    t["total"] = laps.groupby("car_number").size()
    return t.reset_index()
