"""Ingest + normalize one or more configured events.

    uv run python scripts/ingest.py wec_2025_spa_race            # fetch missing raw files, rebuild parquet
    uv run python scripts/ingest.py wec_2025_spa_race --refresh  # re-fetch everything
    uv run python scripts/ingest.py wec_2025_spa_race --offline  # rebuild parquet from raw only
    uv run python scripts/ingest.py wec_2024_spa_race wec_2025_imola_race --skip-existing
"""

import argparse
import logging

from openwec.client import OpenWECAuthError, OpenWECError

from apex.config import PROCESSED_DIR, RAW_DIR, load_events
from apex.ingestion.openwec_source import RawDataError, configure_from_env, ingest_event
from apex.processing.normalize import build_tables, published_dir, write_tables

log = logging.getLogger("ingest")


def run_event(key: str, ev: dict, refresh: bool, offline: bool, has_key: bool) -> None:
    if not offline:
        try:
            ingest_event(key, ev, refresh=refresh)
        except OpenWECAuthError:
            if not has_key:
                raise
            # The SDK says "requires an API key" even when a key was sent and rejected.
            raise SystemExit(
                "OpenWEC rejected the API key (invalid, not yet approved, or revoked). "
                "Check the key at https://openwec.com/api-keys, or remove OPENWEC_API_KEY "
                "from .env to run keyless - every endpoint this pipeline uses is public.")
    # RawDataError here means nothing is published; the previous generation stays live.
    tables = build_tables(RAW_DIR / key, key, ev)
    gen = write_tables(tables, PROCESSED_DIR / key)

    q = tables["quality"]
    focus = tables["entries"].query("is_focus")
    print(f"\n[{key}] Published {gen}")
    print(f"Focus cars: {focus[['car_number', 'team', 'vehicle']].to_dict('records')}")
    print(f"Laps: {len(tables['laps'])} across {tables['laps'].car_number.nunique()} cars")
    print("Quality issues by check:")
    print(q.groupby(["severity", "check"]).size().to_string() if len(q) else "  none")


def main():
    events = load_events()
    p = argparse.ArgumentParser()
    p.add_argument("events", nargs="+", choices=sorted(events), metavar="event")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--skip-existing", action="store_true",
                   help="leave events that already have a published generation untouched")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    has_key = False if a.offline else configure_from_env()
    if not a.offline:
        log.info("API key configured: %s", has_key)
    failed = []
    for key in a.events:
        if a.skip_existing and published_dir(PROCESSED_DIR / key):
            print(f"\n[{key}] already published, skipped (--skip-existing)")
            continue
        try:
            run_event(key, events[key], a.refresh, a.offline, has_key)
        except (RawDataError, OpenWECError) as e:  # one bad event must not stop the others
            log.error("[%s] %s", key, e)
            failed.append(key)
    if failed:
        raise SystemExit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
