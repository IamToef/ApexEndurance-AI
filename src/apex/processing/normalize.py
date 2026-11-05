"""Raw OpenWEC JSON -> validated, normalized tables (Parquet) + a data-quality log.

Lap classification uses only fields the source reports per car per lap:
  crossing_finish_in_pit  -> the lap ended in the pit lane (in-lap)
  flag_at_fl              -> track status when the car crossed the line
Nothing is inferred from lap time alone; slow laps without an observed cause are flagged
`slow_unexplained`, not relabelled as pit or caution laps.
"""

import math
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

# Derived-metric assumption: a green lap slower than this multiple of the car's median green
# lap is excluded from pace metrics (traffic, off, slow zone...). The cause is not observed.
SLOW_FACTOR = 1.05
ELAPSED_TOLERANCE_S = 0.05

FLAG_MAP = {"GF": "green", "FCY": "fcy", "Other": "other_non_green"}

LAP_FIELDS = ["car_number", "driver_name", "lap_number", "lap_time_s", "s1_s", "s2_s", "s3_s",
              "kph", "top_speed_kph", "lap_improvement", "crossing_finish_in_pit",
              "flag_at_fl", "pit_time_s", "elapsed_raw", "hour_raw"]

_DURATION = re.compile(r"^(?:(\d+):)?(?:(\d{1,2}):)?(\d{1,2}(?:\.\d+)?)$")


def parse_duration(text) -> float | None:
    """'2:35.098' -> 155.098, '1:02:22.435' -> 3742.435, '35.1' -> 35.1. Malformed -> None."""
    if not isinstance(text, str):
        return None
    m = _DURATION.match(text.strip())
    if not m:
        return None
    a, b, sec = m.groups()
    if b is None:  # m:ss or ss
        h, mins = 0, int(a or 0)
    else:
        h, mins = int(a), int(b)
    if float(sec) >= 60 or (b is not None and mins >= 60):
        return None
    return round(h * 3600 + mins * 60 + float(sec), 3)


def parse_time_of_day(text) -> float | None:
    """'14:03:27.255' -> seconds since midnight. Needs h:mm:ss; malformed -> None."""
    if not isinstance(text, str) or text.count(":") != 2:
        return None
    s = parse_duration(text)
    return s if s is not None and s < 86400 else None


def norm_name(name) -> str | None:
    """Case/space-insensitive driver name; the source writes 'Charlie EASTWOOD' and 'Charlie Eastwood'."""
    return " ".join(name.casefold().split()) or None if isinstance(name, str) else None


def _issue(issues, car, lap, check, severity, detail):
    issues.append({"car_number": car, "lap_number": lap, "check": check,
                   "severity": severity, "detail": detail})


def _is_number(v) -> bool:
    """A finite real number. bool is excluded although Python treats it as an int."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


POSITIVE_FIELDS = ["lap_time_s", "s1_s", "s2_s", "s3_s", "kph", "top_speed_kph"]
STRING_FIELDS = ["driver_name", "flag_at_fl", "elapsed_raw", "hour_raw"]


def validate_laps(rows: list, issues: list) -> pd.DataFrame:
    """Drop malformed records and duplicate laps, logging every decision.

    Invalid values become null (unknown), never a guessed value. In particular a missing or
    non-boolean `crossing_finish_in_pit` is unknown, not evidence that the car did not pit.
    """
    good = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            _issue(issues, None, None, "malformed_record", "error", f"row {i} is not an object")
            continue
        car, lap = r.get("car_number"), r.get("lap_number")
        if not isinstance(car, str) or not car or not isinstance(lap, int) or isinstance(lap, bool) or lap < 1:
            _issue(issues, car, lap, "malformed_record", "error",
                   f"row {i}: invalid car_number/lap_number")
            continue
        rec = {f: r.get(f) for f in LAP_FIELDS}
        for f in POSITIVE_FIELDS:
            v = rec[f]
            if v is not None and not (_is_number(v) and v > 0):
                _issue(issues, car, lap, "invalid_time", "warning", f"{f}={v!r} set to null")
                rec[f] = None
        v = rec["pit_time_s"]
        if v is not None and not (_is_number(v) and v >= 0):
            _issue(issues, car, lap, "invalid_time", "warning", f"pit_time_s={v!r} set to null")
            rec["pit_time_s"] = None
        for f in STRING_FIELDS:
            if rec[f] is not None and not isinstance(rec[f], str):
                _issue(issues, car, lap, "invalid_field", "warning", f"{f}={rec[f]!r} set to null")
                rec[f] = None
        if rec["lap_improvement"] is not None and not isinstance(rec["lap_improvement"], bool):
            _issue(issues, car, lap, "invalid_field", "warning",
                   f"lap_improvement={rec['lap_improvement']!r} set to null")
            rec["lap_improvement"] = None
        if not isinstance(rec["crossing_finish_in_pit"], bool):
            _issue(issues, car, lap, "pit_flag_unknown", "warning",
                   f"crossing_finish_in_pit={rec['crossing_finish_in_pit']!r}; pit status unknown")
            rec["crossing_finish_in_pit"] = None
        good.append(rec)

    df = pd.DataFrame(good, columns=LAP_FIELDS)
    df["crossing_finish_in_pit"] = df.crossing_finish_in_pit.astype("boolean")  # NA = unknown
    # Numeric dtype even when every value is null (all-None would otherwise be object dtype).
    for f in [*POSITIVE_FIELDS, "pit_time_s"]:
        df[f] = df[f].astype(float)
    df["lap_improvement"] = df.lap_improvement.astype("boolean")
    dup = df.duplicated(["car_number", "lap_number"], keep="first")
    for _, r in df[dup].iterrows():
        first = df[(df.car_number == r.car_number) & (df.lap_number == r.lap_number)].iloc[0]
        # Driver identity is compared normalized, as everywhere else: a casing-only difference
        # is the same record. Any other difference stays a conflict (warning).
        same = (first.drop("driver_name").equals(r.drop("driver_name"))
                and norm_name(first.driver_name) == norm_name(r.driver_name))
        detail = ("identical duplicate dropped" if first.equals(r) else
                  "duplicate dropped; differs only in driver-name casing/spacing" if same else
                  "conflicting duplicate; kept first")
        _issue(issues, r.car_number, int(r.lap_number), "duplicate_lap",
               "info" if same else "warning", detail)
    return df[~dup].sort_values(["car_number", "lap_number"]).reset_index(drop=True)


DERIVED_LAP_COLUMNS = ["pit_status_known", "is_in_lap", "track_status", "is_out_lap",
                       "is_start_lap", "is_after_caution", "lap_type", "is_racing_lap",
                       "is_slow_unexplained", "is_clean_lap", "stint_number", "stint_start_lap",
                       "lap_in_stint", "race_elapsed_s", "time_of_day_s"]

LAP_TYPE_PRIORITY = ["in_lap", "unknown_context", "out_lap", "start", "caution_or_other",
                     "after_caution", "green"]  # first match wins


def classify_laps(df: pd.DataFrame, issues: list) -> pd.DataFrame:
    """Add observed/derived lap-type columns per car. Input must be validated.

    Laps whose own pit status is unknown, or whose previous lap is missing or has an unknown
    pit status, get lap_type `unknown_context`: we cannot tell whether they are out-laps or
    follow a caution, so they never count as clean laps.
    """
    out = []
    for car, g in df.groupby("car_number", sort=False):
        g = g.sort_values("lap_number").copy()
        flag = g.crossing_finish_in_pit.astype("boolean")
        prev_exists = g.lap_number.diff().eq(1)  # previous lap present (no gap)
        g["pit_status_known"] = flag.notna().to_numpy(bool)
        g["is_in_lap"] = flag.fillna(False).to_numpy(bool)  # only observed pit entries
        prev_in = g.is_in_lap.shift(fill_value=False)
        prev_known = g.pit_status_known.shift(fill_value=True)
        g["track_status"] = g.flag_at_fl.map(FLAG_MAP).fillna("unknown")
        g["is_out_lap"] = prev_exists & prev_in
        g["is_start_lap"] = g.lap_number.eq(1)
        g["is_after_caution"] = prev_exists & g.track_status.shift().ne("green") & g.lap_number.gt(1)
        unknown = ~g.pit_status_known | (g.lap_number.gt(1) & (~prev_exists | ~prev_known))

        conditions = {
            "in_lap": g.is_in_lap, "unknown_context": unknown, "out_lap": g.is_out_lap,
            "start": g.is_start_lap, "caution_or_other": g.track_status.ne("green"),
            "after_caution": g.is_after_caution,
        }
        g["lap_type"] = "green"
        for t in reversed(LAP_TYPE_PRIORITY[:-1]):
            g.loc[conditions[t], "lap_type"] = t

        g["is_racing_lap"] = g.lap_type.eq("green") & g.lap_time_s.notna()
        med = g.loc[g.is_racing_lap, "lap_time_s"].median()
        g["is_slow_unexplained"] = g.is_racing_lap & (g.lap_time_s > SLOW_FACTOR * med)
        g["is_clean_lap"] = g.is_racing_lap & ~g.is_slow_unexplained

        # A stint starts right after each observed in-lap, even if that out-lap is missing
        # from the data. Offsets come from lap numbers, so gaps don't compress them.
        g["stint_number"] = 1 + prev_in.cumsum()
        starts = [1] + (g.lap_number[g.is_in_lap] + 1).tolist()
        g["stint_start_lap"] = [starts[k - 1] for k in g.stint_number]
        g["lap_in_stint"] = g.lap_number - g.stint_start_lap + 1

        g["race_elapsed_s"] = g.elapsed_raw.map(parse_duration).astype(float)
        tod = g.hour_raw.map(parse_time_of_day).astype(float)
        wraps = tod.diff().lt(-43200).cumsum()  # midnight crossing in 24h races
        g["time_of_day_s"] = tod + 86400 * wraps
        out.append(g)
        _check_car(car, g, issues)
    if not out:  # keep the full schema so downstream code sees the same columns
        return df.reindex(columns=[*df.columns, *DERIVED_LAP_COLUMNS])
    return pd.concat(out, ignore_index=True)


def _check_car(car, g, issues):
    laps = g.lap_number.tolist()
    missing = sorted(set(range(1, max(laps) + 1)) - set(laps))
    if missing:
        _issue(issues, car, None, "missing_laps", "warning", f"lap numbers missing: {missing}")
    for col in ["lap_time_s", "driver_name", "flag_at_fl"]:
        n = int(g[col].isna().sum())
        if n:
            _issue(issues, car, None, f"null_{col}", "warning", f"{n} laps")
    sec = (g.s1_s + g.s2_s + g.s3_s - g.lap_time_s).abs()
    for _, r in g[sec > ELAPSED_TOLERANCE_S].iterrows():
        _issue(issues, car, int(r.lap_number), "sector_sum_mismatch", "warning",
               f"s1+s2+s3 differs from lap time by {sec[_]:.3f}s")
    # Event-order consistency: elapsed must increase by the lap time.
    e = g.race_elapsed_s
    if e.isna().any():
        _issue(issues, car, None, "unparsed_elapsed", "warning", f"{int(e.isna().sum())} laps")
    step = e.diff() - g.lap_time_s
    bad = g[g.lap_number.diff().eq(1) & step.abs().gt(ELAPSED_TOLERANCE_S)]
    for _, r in bad.iterrows():
        _issue(issues, car, int(r.lap_number), "elapsed_inconsistent", "warning",
               f"elapsed step differs from lap time by {step[_]:+.3f}s")
    if not e.dropna().is_monotonic_increasing:
        _issue(issues, car, None, "elapsed_not_monotonic", "error", "race elapsed time goes back")
    if not g.time_of_day_s.dropna().is_monotonic_increasing:
        _issue(issues, car, None, "time_of_day_not_monotonic", "error", "crossing times go back")
    # Cross-check: the source fills pit_time_s on the lap after a pit entry (out-lap).
    mism = g[g.is_out_lap != g.pit_time_s.notna()]
    for _, r in mism.iterrows():
        _issue(issues, car, int(r.lap_number), "pit_marker_mismatch", "warning",
               "in-lap/out-lap sequence disagrees with pit_time_s presence")
    for _, r in g[g.is_slow_unexplained].iterrows():
        _issue(issues, car, int(r.lap_number), "slow_unexplained", "info",
               f"green lap {r.lap_time_s:.3f}s, no pit or flag observed")


def build_tables(raw_dir: Path, event_key: str, ev: dict) -> dict[str, pd.DataFrame]:
    """Raw files of one completed ingestion -> normalized tables.

    Raises RawDataError if the raw directory has no completed ingestion for this config, or
    if session/results are missing, damaged or from another session. Per-car files that are
    missing or empty are reported in the quality table instead.
    """
    from apex.ingestion.openwec_source import RawDataError, RawStore

    store = RawStore(raw_dir.name, raw_dir.parent)
    sid = store.require_complete(ev)
    issues: list = []

    def required(name):
        data = store.load_for_session(name, sid)
        if data is None:
            raise RawDataError(f"{raw_dir / name}.json is missing, damaged or not from session "
                               f"{sid}. Re-run ingestion.")
        return data

    session = required("session")
    results_raw = required("results")
    focus = {k: v.lower() for k, v in ev.get("focus", {}).items()}

    entries, drivers, results = [], [], []
    for r in results_raw:
        is_focus = bool(focus) and all(v in str(r.get(k, "")).lower() for k, v in focus.items())
        entries.append({k: r.get(k) for k in
                        ["car_number", "car_class", "team", "vehicle", "tyre_supplier"]}
                       | {"is_focus": is_focus})
        results.append({k: r.get(k) for k in
                        ["position", "car_number", "status", "laps_completed", "total_time_s",
                         "gap_to_first_s", "fl_lap_number", "fl_time_s", "fl_kph"]})
        for d in r.get("drivers") or []:
            full = f"{d.get('first_name', '')} {d.get('last_name', '')}".strip()
            drivers.append({"car_number": r["car_number"], "driver_id": d.get("id"),
                            "slot": d.get("slot"), "first_name": d.get("first_name"),
                            "last_name": d.get("last_name"), "full_name": full,
                            "country": d.get("country")})
    entries, results = pd.DataFrame(entries), pd.DataFrame(results)
    # Some sources (e.g. WEC 2024 Spa) list no drivers at all; keep the schema anyway.
    drivers = pd.DataFrame(drivers, columns=["car_number", "driver_id", "slot", "first_name",
                                             "last_name", "full_name", "country"])
    if drivers.empty:
        _issue(issues, None, None, "drivers_unavailable", "warning",
               "classification lists no drivers; lap driver names cannot be linked to ids")
    if not entries.is_focus.any():
        _issue(issues, None, None, "no_focus_cars", "error", f"no entry matches {focus}")

    # Every car of the configured classes is expected to have timing. Report each one that
    # doesn't, so a car can never disappear from the analysis silently.
    classes = {c.upper() for c in ev["classes"]}
    lap_rows, stint_rows = [], []
    for r in results_raw:
        if str(r.get("car_class") or "").upper() not in classes:
            continue
        car, done = r["car_number"], r.get("laps_completed")
        drove = not (isinstance(done, int) and done == 0)  # unknown count -> laps expected
        data = store.load_for_session(f"laps_{car}", sid)
        if data is None:
            _issue(issues, car, None, "timing_unavailable", "error" if drove else "info",
                   f"no valid lap file for this session; classification says {done} laps")
        elif not isinstance(data, list) or not data:
            _issue(issues, car, None, "timing_empty", "error" if drove else "info",
                   f"lap file has no laps; classification says {done} laps")
        else:
            lap_rows += data
        stints = store.load_for_session(f"stints_{car}", sid)
        if isinstance(stints, list):
            stint_rows += stints
        else:
            _issue(issues, car, None, "source_stints_unavailable", "warning",
                   "no valid source stint file; stint cross-check skipped for this car")
    laps = classify_laps(validate_laps(lap_rows, issues), issues)

    if not laps.empty:
        # Link lap driver names to result driver ids (source casing differs, e.g. "EASTWOOD").
        key = drivers.assign(k=drivers.full_name.map(norm_name))
        laps["k"] = laps.driver_name.map(norm_name)
        laps = laps.merge(key[["car_number", "k", "driver_id"]], on=["car_number", "k"],
                          how="left").drop(columns="k")
        for (car, name), _ in laps[laps.driver_id.isna()].groupby(["car_number", "driver_name"]):
            _issue(issues, car, None, "driver_unmatched", "warning", f"'{name}' not in entry")
        counts = laps.groupby("car_number").lap_number.max()
        for _, r in results[results.car_number.isin(counts.index)].iterrows():
            if counts[r.car_number] != r.laps_completed:
                _issue(issues, r.car_number, None, "lap_count_mismatch", "warning",
                       f"laps data ends at {counts[r.car_number]}, "
                       f"classification says {r.laps_completed}")

        # Cross-check our stint split against the source's own stint table.
        if stint_rows:
            src = pd.DataFrame(stint_rows).groupby("car_number").size()
            ours = laps.groupby("car_number").stint_number.max()
            for car in src.index.intersection(ours.index):  # absent files reported above
                if src[car] != ours[car]:
                    _issue(issues, car, None, "stint_count_mismatch", "warning",
                           f"derived {ours[car]} stints, source reports {src[car]}")

    pit_values = sorted(laps.pit_time_s.dropna().unique().tolist()) if not laps.empty else []
    if pit_values and all(float(v).is_integer() for v in pit_values):
        _issue(issues, None, None, "pit_time_unreliable", "warning",
               f"pit_time_s only takes whole numbers {pit_values[:8]}; looks like truncated "
               "minutes, so it is used only as a pit marker, never as a duration")

    race_control = store.load_for_session("race_control", sid)
    if race_control is None:
        _issue(issues, None, None, "race_control_unavailable", "warning",
               "no valid race-control file for this session")

    meta = pd.DataFrame([{"event_key": event_key, "series": ev["series"], "year": ev["year"],
                          "event": ev["event"], "session_id": session["id"],
                          "session_name": session["name"], "session_at": session["session_at"],
                          "classes": ",".join(ev["classes"])}])
    return {
        "session": meta,
        "entries": entries,
        "drivers": drivers,
        "results": results,
        "laps": laps,
        "race_control": pd.DataFrame(race_control or [], columns=[
            "flag", "label", "start_lap", "end_lap", "duration_laps"]),
        "source_stints": pd.DataFrame(stint_rows),
        "quality": pd.DataFrame(issues, columns=["car_number", "lap_number", "check",
                                                 "severity", "detail"]),
    }


TABLES = ["session", "entries", "drivers", "results", "laps", "race_control", "source_stints",
          "quality"]


def write_tables(tables: dict[str, pd.DataFrame], event_dir: Path) -> Path:
    """Publish a complete generation of tables, all or nothing.

    Tables are written and read back in a staging directory, which is then renamed to
    gen-<timestamp>. Readers find it through the CURRENT file, which is replaced atomically
    last, so a failure at any point leaves the previous generation published. Keeps the
    current and one previous generation. Assumes one writer per event at a time.
    """
    if set(tables) != set(TABLES):
        raise ValueError(f"expected tables {TABLES}, got {sorted(tables)}")
    event_dir.mkdir(parents=True, exist_ok=True)
    for leftover in event_dir.glob(".staging-*"):  # from a writer that was killed
        shutil.rmtree(leftover, ignore_errors=True)
    gen = f"gen-{datetime.now(UTC):%Y%m%dT%H%M%S%f}-{uuid.uuid4().hex[:6]}"
    stage = event_dir / f".staging-{gen}"
    stage.mkdir()
    try:
        for name, df in tables.items():
            df.to_parquet(stage / f"{name}.parquet", index=False)
        for name, df in tables.items():
            if len(pd.read_parquet(stage / f"{name}.parquet")) != len(df):
                raise OSError(f"{name}.parquet did not read back with {len(df)} rows")
        stage.rename(event_dir / gen)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    tmp = event_dir / "CURRENT.tmp"
    tmp.write_text(gen, "utf-8")
    tmp.replace(event_dir / "CURRENT")
    for old in sorted(p for p in event_dir.glob("gen-*") if p.name != gen)[:-1]:
        shutil.rmtree(old, ignore_errors=True)
    return event_dir / gen


def published_dir(event_dir: Path) -> Path | None:
    """The generation readers should use, or None if nothing complete is published."""
    try:
        gen = (event_dir / "CURRENT").read_text("utf-8").strip()
    except OSError:
        return None
    d = event_dir / gen
    if gen.startswith("gen-") and all((d / f"{t}.parquet").exists() for t in TABLES):
        return d
    return None
