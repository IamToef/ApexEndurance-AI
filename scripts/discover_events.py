"""List the race sessions OpenWEC actually serves, as ready-to-paste events.yaml entries.

    uv run python scripts/discover_events.py                       # WEC 2024 + 2025
    uv run python scripts/discover_events.py --series WEC --years 2025 --check-laps

Read-only. --check-laps adds one results request per session to count cars per class.
"""

import argparse
import re

from apex.ingestion.openwec_source import configure_from_env, get_with_retry


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--series", default="WEC")
    p.add_argument("--years", nargs="+", type=int, default=[2024, 2025])
    p.add_argument("--check-laps", action="store_true")
    a = p.parse_args()
    configure_from_env()
    for year in a.years:
        for ev in get_with_retry(f"/series/{a.series}/seasons/{year}/events"):
            sessions = get_with_retry(f"/series/{a.series}/seasons/{year}/events/{ev['id']}/sessions")
            for s in sessions:
                if s["name"].lower() != "race":
                    continue
                slug = re.sub(r"[^a-z0-9]+", "_", ev["name"].lower()).strip("_")
                note = f"event_id {ev['id']}, session_id {s['id']}, {s.get('session_at')}"
                if a.check_laps:
                    res = get_with_retry(f"/sessions/{s['id']}/results")
                    classes = {}
                    for r in res:
                        classes[r.get("car_class")] = classes.get(r.get("car_class"), 0) + 1
                    note += f", cars per class {classes}"
                print(f"# {note}\n{a.series.lower()}_{year}_{slug}_race:\n"
                      f"  series: {a.series}\n  year: {year}\n  event: {ev['name']}\n"
                      f"  session: {s['name']}\n  classes: [LMGT3]\n"
                      f"  focus: {{team: TF Sport, vehicle: Corvette}}\n")


if __name__ == "__main__":
    main()
