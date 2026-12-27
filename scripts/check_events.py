"""Exclusion checks for new events (spec 2.3, section 3.3). Read-only, no network.

    uv run python scripts/check_events.py wec_2024_losail_race wec_2024_le_mans_race

Prints data-quality shares only: it never fits a model and never computes a model or baseline error.
The thresholds were fixed before any model result was seen: do not tune them.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from apex.config import PROCESSED_DIR, load_events
from apex.ml.dataset import build_samples, validate_samples
from apex.processing.normalize import published_dir

MAX_ERROR_CARS = 2
MIN_LAP_SHARE = 0.95
MAX_SHARE = 0.05
SHARES = {"flagged": "4: flagged laps", "unknown_context": "5: unknown_context",
          "no_flag": "5: empty flag_at_fl", "no_lap_time": "5: empty lap_time_s"}


def check(event_dir: Path) -> dict:
    """Counts and shares for one event; `reasons` is empty when the event passes."""
    gen = published_dir(Path(event_dir))
    if gen is None:
        return {"reasons": ["1: no published data (ingest failed or was not run)"]}
    t = {n: pd.read_parquet(gen / f"{n}.parquet")
         for n in ["session", "entries", "results", "laps", "quality"]}
    laps, q, entries = t["laps"], t["quality"], t["entries"]
    errors = validate_samples(build_samples(laps, entries, t["session"], q))

    error_cars = q[q.severity.eq("error") & q.check.ne("no_focus_cars")].car_number.nunique()
    classes = t["session"].classes.iloc[0].upper().split(",")
    cars = entries.car_number[entries.car_class.str.upper().isin(classes)]
    completed = int(t["results"].laps_completed[t["results"].car_number.isin(cars)].sum())
    lap_share = len(laps) / completed if completed else 0.0

    bad = q[q.severity.isin(["warning", "error"]) & q.lap_number.notna()]
    flagged = set(zip(bad.car_number, bad.lap_number.astype(int)))
    shares = {
        "flagged": sum(k in flagged for k in zip(laps.car_number, laps.lap_number))
        / max(len(laps), 1),  # no laps at all is excluded by rule 3, not a crash
        "unknown_context": laps.lap_type.eq("unknown_context").mean(),
        "no_flag": laps.flag_at_fl.isna().mean(),
        "no_lap_time": laps.lap_time_s.isna().mean(),
    }

    reasons = [f"1: {'; '.join(errors)}"] if errors else []
    if error_cars > MAX_ERROR_CARS:
        reasons.append(f"2: {error_cars} cars with errors")
    if lap_share < MIN_LAP_SHARE:
        reasons.append(f"3: {lap_share:.2%} of completed laps")
    reasons += [f"{label} {shares[k]:.2%}" for k, label in SHARES.items() if shares[k] > MAX_SHARE]
    return shares | {"sample_errors": len(errors), "error_cars": int(error_cars), "laps": len(laps),
                     "laps_completed": completed, "lap_share": lap_share,
                     "cars": int(laps.car_number.nunique()), "reasons": reasons}


def row(key: str, r: dict) -> str:
    verdict = "Loại" if r["reasons"] else "Đạt"
    why = "; ".join(r["reasons"]) or "-"
    if "laps" not in r:
        return f"| `{key}` |{' - |' * 8} {verdict} | {why} |"
    cells = [r["sample_errors"], r["error_cars"],
             f"{r['lap_share']:.2%} ({r['laps']}/{r['laps_completed']})", r["cars"],
             *(f"{r[k]:.2%}" for k in SHARES)]
    return f"| `{key}` | {' | '.join(map(str, cells))} | {verdict} | {why} |"


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Vietnamese table on a cp1252 console
    events = load_events()
    p = argparse.ArgumentParser()
    p.add_argument("events", nargs="+", choices=sorted(events), metavar="event")
    a = p.parse_args()
    print("| Chặng | (1) lỗi `validate_samples` | (2) xe có lỗi (tối đa 2) | (3) đủ vòng (≥95%) "
          "| Xe | (4) vòng bị cảnh báo (≤5%) | (5) `unknown_context` (≤5%) "
          "| (5) trống `flag_at_fl` (≤5%) | (5) trống `lap_time_s` (≤5%) | Kết quả | Lý do |")
    print("|---" * 11 + "|")
    for key in a.events:
        print(row(key, check(PROCESSED_DIR / key)))


if __name__ == "__main__":
    main()
