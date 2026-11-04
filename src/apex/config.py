"""Event configuration and data paths."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = ROOT / "configs" / "events.yaml"
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"


def load_events(path: Path = CONFIG_FILE) -> dict:
    events = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for key, ev in events.items():
        missing = {"series", "year", "event", "session", "classes"} - ev.keys()
        if missing:
            raise ValueError(f"Event '{key}' in {path} is missing {sorted(missing)}")
        ev.setdefault("focus", {})
    return events
