"""Fetch raw OpenWEC JSON for one configured event and keep it on disk unchanged.

Every response is written as-is to data/raw/<event_key>/<name>.json and recorded in
manifest.json (endpoint, fetch time, sha256). Files already present are skipped, so a
failed run can be re-run without re-fetching or duplicating anything.
"""

import hashlib
import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import openwec
from openwec.client import OpenWECRateLimitError, OpenWECServerError
from openwec.client import _get as sdk_get  # raw JSON; the SDK's DataFrames drop nesting

from apex.config import RAW_DIR, ROOT

log = logging.getLogger(__name__)

RETRYABLE = (OpenWECRateLimitError, OpenWECServerError, httpx.TransportError)


def read_env_file(path: Path) -> dict[str, str]:
    """Minimal .env reader: KEY=value lines, '#' comments, optional surrounding quotes."""
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text("utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip().removeprefix("export ").strip()] = v.strip().strip("\"'")
    return out


def configure_from_env(env_file: Path = ROOT / ".env") -> bool:
    """Use OPENWEC_API_KEY from the environment, else from .env. Never logs the key.

    Returns whether a key is configured. A shell variable wins over the .env file.
    """
    key = (os.environ.get("OPENWEC_API_KEY") or read_env_file(env_file).get("OPENWEC_API_KEY", ""))
    key = key.strip()
    if key:
        openwec.configure(api_key=key)
    return bool(key)


def get_with_retry(path: str, params: dict | None = None, attempts: int = 4):
    for attempt in range(1, attempts + 1):
        try:
            return sdk_get(path, params)
        except RETRYABLE as e:
            if attempt == attempts:
                raise
            wait = getattr(e, "retry_after", None) or 2**attempt
            log.warning("%s on %s (attempt %d/%d), waiting %.0fs",
                        type(e).__name__, path, attempt, attempts, wait)
            time.sleep(wait)


class RawDataError(RuntimeError):
    """Raw data on disk is incomplete or belongs to a different session than the config."""


def _identity(ev: dict, session_id: int | None = None) -> dict:
    ident = {k: ev[k] for k in ("series", "year", "event", "session")}
    return ident | ({"session_id": session_id} if session_id is not None else {})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)  # atomic: readers see the old or the new file, never half of one


class RawStore:
    """One directory per event: <name>.json files + manifest.json.

    manifest["_state"] records which session the files belong to and whether the last
    ingestion finished. A cached file is reused only if its manifest entry names the same
    endpoint and params and its bytes still match the recorded sha256.
    """

    def __init__(self, event_key: str, root: Path = RAW_DIR):
        self.dir = root / event_key
        self.dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.dir / "manifest.json"
        self.manifest = self._read_manifest()

    def _read_manifest(self) -> dict:
        if not self.manifest_path.exists():
            return {}
        try:
            manifest = json.loads(self.manifest_path.read_text("utf-8"))
            if isinstance(manifest, dict):
                return manifest
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
        # Keep the damaged file for inspection; with an empty manifest nothing cached is
        # trusted, so every file is re-fetched instead of the run failing forever.
        bad = self.manifest_path.with_name(f"manifest.json.corrupt-{datetime.now(UTC):%Y%m%dT%H%M%S%f}")
        self.manifest_path.replace(bad)
        log.warning("manifest unreadable, moved to %s; cached files will be re-fetched", bad.name)
        return {}

    def _write_manifest(self) -> None:
        _atomic_write(self.manifest_path, json.dumps(self.manifest, indent=1).encode("utf-8"))

    @property
    def state(self) -> dict:
        return self.manifest.get("_state", {})

    def set_state(self, **state) -> None:
        self.manifest["_state"] = state
        self._write_manifest()

    def valid(self, name: str, path: str | None = None, params: dict | None = None) -> bool:
        entry = self.manifest.get(name)
        f = self.dir / f"{name}.json"
        if not isinstance(entry, dict) or not f.exists():
            return False
        if path is not None and (entry.get("endpoint") != path or entry.get("params") != params):
            return False
        data = f.read_bytes()
        # Manifests written before 2026-11-04 hashed the text before Windows CRLF translation.
        return entry.get("sha256") in (hashlib.sha256(data).hexdigest(),
                                       hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest())

    def load(self, name: str):
        return json.loads((self.dir / f"{name}.json").read_text("utf-8"))

    def load_for_session(self, name: str, session_id: int):
        """Data if the file is intact and was fetched for this session, else None."""
        endpoint = (self.manifest.get(name) or {}).get("endpoint") or ""
        ok = endpoint == f"/sessions/{session_id}" or endpoint.startswith(f"/sessions/{session_id}/")
        return self.load(name) if ok and self.valid(name) else None

    def save(self, name: str, data, path: str, params: dict | None) -> None:
        body = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
        _atomic_write(self.dir / f"{name}.json", body)  # hash below = exact bytes on disk
        self.manifest[name] = {
            "endpoint": path,
            "params": params,
            "fetched_at_utc": _now(),
            "sha256": hashlib.sha256(body).hexdigest(),
            "records": len(data) if isinstance(data, list) else 1,
            "source": f"OpenWEC API via openwec {openwec.__version__}",
        }
        self._write_manifest()

    def fetch(self, name: str, path: str, params: dict | None = None, refresh_after: str | None = None):
        entry = self.manifest.get(name) or {}
        stale = refresh_after is not None and entry.get("fetched_at_utc", "") < refresh_after
        if stale or not self.valid(name, path, params):
            self.save(name, get_with_retry(path, params), path, params)
            log.info("fetched %s", name)
        return self.load(name)

    def require_complete(self, ev: dict) -> int:
        """Session id of a finished ingestion matching this config, else RawDataError."""
        st = self.state
        if not st.get("complete"):
            raise RawDataError(f"{self.dir}: no completed ingestion recorded. Run "
                               f"`uv run python scripts/ingest.py {self.dir.name}` first.")
        ident = st.get("identity") or {}
        if {k: ident.get(k) for k in _identity(ev)} != _identity(ev):
            raise RawDataError(f"{self.dir}: raw data was fetched for {ident}, but the config "
                               f"now says {_identity(ev)}. Re-run ingestion with --refresh.")
        return ident["session_id"]


def ingest_event(event_key: str, ev: dict, refresh: bool = False, root: Path = RAW_DIR) -> Path:
    """Resolve the session through the SDK, then store every raw response we need."""
    store = RawStore(event_key, root)
    session = openwec.Session(ev["series"], ev["year"], ev["event"], ev["session"])
    log.info("resolved %r", session)
    sid = session.id
    identity = _identity(ev, sid)

    prev = store.state
    if prev.get("identity") not in (None, identity) and not refresh:
        raise RawDataError(f"{store.dir} holds data for {prev['identity']}, not {identity}. "
                           "Use --refresh to replace it.")
    # A refresh that crashed half-way is resumed: files older than its start are re-fetched.
    pending = None if prev.get("complete", True) else prev.get("refresh_started_utc")
    refresh_after = _now() if refresh else pending
    store.set_state(identity=identity, complete=False, refresh_started_utc=refresh_after)

    store.fetch("session", f"/sessions/{sid}", refresh_after=refresh_after)
    results = store.fetch("results", f"/sessions/{sid}/results", refresh_after=refresh_after)
    store.fetch("race_control", f"/sessions/{sid}/race-control", refresh_after=refresh_after)

    classes = {c.upper() for c in ev["classes"]}
    cars = [r["car_number"] for r in results if (r.get("car_class") or "").upper() in classes]
    for car in cars:
        store.fetch(f"laps_{car}", f"/sessions/{sid}/laps/{car}", refresh_after=refresh_after)
        store.fetch(f"stints_{car}", f"/sessions/{sid}/stints", {"car": car},
                    refresh_after=refresh_after)
    store.set_state(identity=identity, complete=True, refresh_started_utc=None)
    log.info("%d cars in %s", len(cars), sorted(classes))
    return store.dir
