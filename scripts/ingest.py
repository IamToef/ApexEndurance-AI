"""Ingest + normalize one configured event.

    uv run python scripts/ingest.py wec_2025_spa_race            # fetch missing raw files, rebuild parquet
    uv run python scripts/ingest.py wec_2025_spa_race --refresh  # re-fetch everything
    uv run python scripts/ingest.py wec_2025_spa_race --offline  # rebuild parquet from raw only
"""

import argparse
import logging

from openwec.client import OpenWECAuthError

from apex.config import PROCESSED_DIR, RAW_DIR, load_events
from apex.ingestion.openwec_source import RawDataError, configure_from_env, ingest_event
from apex.processing.normalize import build_tables, write_tables


def main():
    events = load_events()
    p = argparse.ArgumentParser()
    p.add_argument("event", choices=sorted(events))
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ev = events[a.event]

    if not a.offline:
        has_key = configure_from_env()
        logging.getLogger("ingest").info("API key configured: %s", has_key)
        try:
            ingest_event(a.event, ev, refresh=a.refresh)
        except OpenWECAuthError:
            if not has_key:
                raise
            # The SDK says "requires an API key" even when a key was sent and rejected.
            raise SystemExit(
                "OpenWEC rejected the API key (invalid, not yet approved, or revoked). "
                "Check the key at https://openwec.com/api-keys, or remove OPENWEC_API_KEY "
                "from .env to run keyless - every endpoint this pipeline uses is public.")
        except RawDataError as e:
            raise SystemExit(str(e)) from None
    try:
        tables = build_tables(RAW_DIR / a.event, a.event, ev)
    except RawDataError as e:  # nothing is published; the previous generation stays live
        raise SystemExit(str(e)) from None
    gen = write_tables(tables, PROCESSED_DIR / a.event)

    q = tables["quality"]
    focus = tables["entries"].query("is_focus")
    print(f"\nPublished {gen}")
    print(f"Focus cars: {focus[['car_number', 'team', 'vehicle']].to_dict('records')}")
    print(f"Laps: {len(tables['laps'])} across {tables['laps'].car_number.nunique()} cars")
    print("Quality issues by check:")
    print(q.groupby(["severity", "check"]).size().to_string() if len(q) else "  none")


if __name__ == "__main__":
    main()
