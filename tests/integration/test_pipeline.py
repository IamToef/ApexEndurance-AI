"""End-to-end with a mocked OpenWEC API: ingest -> raw -> parquet -> dashboard."""

import json
import logging

import pytest
from conftest import EVENT
from openwec.client import OpenWECAuthError, OpenWECRateLimitError, OpenWECServerError

from apex import config
from apex.ingestion import openwec_source as src
from apex.processing.normalize import build_tables, write_tables


def test_ingest_stores_raw_and_manifest(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    names = {p.stem for p in d.glob("*.json")} - {"manifest"}
    assert names == {"session", "results", "race_control", "laps_1", "laps_2", "stints_1", "stints_2"}
    man = json.loads((d / "manifest.json").read_text())
    assert man["laps_1"]["endpoint"] == "/sessions/772/laps/1" and len(man["laps_1"]["sha256"]) == 64
    assert "laps_9" not in man  # HYPERCAR not in configured classes


def test_rerun_skips_existing_files(fake_api, tmp_path):
    src.ingest_event("t", EVENT, root=tmp_path)
    n = len(fake_api.calls)
    src.ingest_event("t", EVENT, root=tmp_path)
    assert len(fake_api.calls) - n == 2  # only session resolution, no data refetch
    src.ingest_event("t", EVENT, root=tmp_path, refresh=True)
    man = json.loads((tmp_path / "t" / "manifest.json").read_text())
    assert len(man) == 8 and man["_state"]["complete"]  # 7 files + state; never duplicated


def test_retries_rate_limit_and_server_errors(fake_api, tmp_path, monkeypatch):
    slept = []
    monkeypatch.setattr(src.time, "sleep", slept.append)
    fake_api.fail["/sessions/772/laps/1"] = [OpenWECRateLimitError("x", retry_after=7),
                                             OpenWECServerError("y")]
    src.ingest_event("t", EVENT, root=tmp_path)
    assert slept == [7, 4]  # Retry-After honoured, then exponential backoff


def test_gives_up_after_attempts_and_does_not_retry_auth(fake_api, tmp_path, monkeypatch):
    monkeypatch.setattr(src.time, "sleep", lambda s: None)
    fake_api.fail["/sessions/772/results"] = [OpenWECServerError("down")] * 4
    with pytest.raises(OpenWECServerError):
        src.ingest_event("t", EVENT, root=tmp_path)
    fake_api.fail["/sessions/772/results"] = [OpenWECAuthError("no key")]
    with pytest.raises(OpenWECAuthError):
        src.ingest_event("t", EVENT, root=tmp_path)


def test_api_key_never_written(fake_api, tmp_path, monkeypatch, caplog):
    import openwec.client
    monkeypatch.setattr(openwec.client._config, "api_key", None)
    monkeypatch.setenv("OPENWEC_API_KEY", "owec_SECRET123")
    caplog.set_level(logging.DEBUG)
    assert src.configure_from_env()
    src.ingest_event("t", EVENT, root=tmp_path)
    written = "".join(p.read_text() for p in (tmp_path / "t").glob("*.json"))
    assert "SECRET123" not in written and "SECRET123" not in caplog.text


def test_key_from_env_file_and_shell_wins(tmp_path, monkeypatch):
    import openwec.client
    monkeypatch.setattr(openwec.client._config, "api_key", None)
    monkeypatch.delenv("OPENWEC_API_KEY", raising=False)
    env = tmp_path / ".env"
    assert not src.configure_from_env(env)  # no file, no variable -> keyless
    env.write_text('# comment\nOTHER=x\nOPENWEC_API_KEY="owec_FILE"\n')
    assert src.configure_from_env(env) and openwec.client._config.api_key == "owec_FILE"
    monkeypatch.setenv("OPENWEC_API_KEY", "owec_SHELL")
    assert src.configure_from_env(env) and openwec.client._config.api_key == "owec_SHELL"


def test_build_tables_discovers_focus_from_results(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    t = build_tables(d, "t", EVENT)
    assert t["entries"].query("is_focus").car_number.tolist() == ["1"]
    assert t["laps"].driver_id.notna().all()  # case-insensitive driver matching
    assert len(t["laps"]) == 20
    assert set(t["quality"].check) == {"slow_unexplained", "pit_time_unreliable"}


def test_no_focus_match_is_an_error(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    t = build_tables(d, "t", EVENT | {"focus": {"vehicle": "Batmobile"}})
    assert "no_focus_cars" in set(t["quality"].check)


def test_dashboard_runs_on_processed_data(fake_api, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    d = src.ingest_event("t", EVENT, root=tmp_path / "raw")
    write_tables(build_tables(d, "t", EVENT), tmp_path / "processed" / "t")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "processed")
    at = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    assert len(at.tabs) == 6 and "SPA FRANCORCHAMPS" in at.title[0].value


# --- Finding #3: expected cars without timing -----------------------------------------------

def checks(tables):
    q = tables["quality"]
    return {(r.car_number, r.check, r.severity) for r in q.itertuples()}


def test_missing_lap_file_is_an_error_not_a_silent_omission(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    (d / "laps_1.json").unlink()
    (d / "stints_1.json").unlink()
    t = build_tables(d, "t", EVENT)
    assert ("1", "timing_unavailable", "error") in checks(t)
    assert ("1", "source_stints_unavailable", "warning") in checks(t)
    assert t["laps"].car_number.unique().tolist() == ["2"]


def test_damaged_lap_file_is_not_used(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    (d / "laps_1.json").write_text("[]")  # bytes no longer match the manifest hash
    assert ("1", "timing_unavailable", "error") in checks(build_tables(d, "t", EVENT))


def test_empty_lap_response_is_an_error(fake_api, tmp_path):
    fake_api.laps["1"] = []
    d = src.ingest_event("t", EVENT, root=tmp_path)
    assert ("1", "timing_empty", "error") in checks(build_tables(d, "t", EVENT))


def test_zero_lap_entry_without_timing_is_only_info(fake_api, tmp_path, monkeypatch):
    import conftest
    zero = [dict(r, laps_completed=0) if r["car_number"] == "1" else r for r in conftest.RESULTS]
    monkeypatch.setattr(conftest, "RESULTS", zero)
    fake_api.laps["1"] = []
    d = src.ingest_event("t", EVENT, root=tmp_path)
    found = checks(build_tables(d, "t", EVENT))
    assert ("1", "timing_empty", "info") in found
    assert ("1", "timing_empty", "error") not in found


def test_dashboard_reports_cars_without_timing(fake_api, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    d = src.ingest_event("t", EVENT, root=tmp_path / "raw")
    (d / "laps_1.json").unlink()
    write_tables(build_tables(d, "t", EVENT), tmp_path / "processed" / "t")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "processed")
    at = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    assert any("#1" in e.value for e in at.error)


def test_dashboard_with_no_pit_entries_and_no_clean_laps(fake_api, tmp_path, monkeypatch):
    """Findings #1 and #2 through the real dashboard script."""
    from conftest import make_laps
    from streamlit.testing.v1 import AppTest
    fake_api.laps["1"] = make_laps("1", [100])  # one lap, no clean lap, no pit entry
    fake_api.laps["2"] = make_laps("2", [100] * 4)  # clean laps, no pit entry
    d = src.ingest_event("t", EVENT, root=tmp_path / "raw")
    write_tables(build_tables(d, "t", EVENT), tmp_path / "processed" / "t")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "processed")
    at = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    for choice in (["#1 "], ["#2 "], ["#1 ", "#2 "]):
        opts = at.sidebar.multiselect[0].options
        at.sidebar.multiselect[0].set_value([o for o in opts if o.startswith(tuple(choice))]).run()
        assert not at.exception, (choice, at.exception)


# --- Finding #6: all-or-nothing publication -------------------------------------------------

def test_failed_publish_keeps_previous_generation(fake_api, tmp_path, monkeypatch):
    import pandas as pd

    from apex.processing.normalize import published_dir
    d = src.ingest_event("t", EVENT, root=tmp_path / "raw")
    out = tmp_path / "processed" / "t"
    first = write_tables(build_tables(d, "t", EVENT), out)
    assert published_dir(out) == first

    changed = build_tables(d, "t", EVENT)
    changed["session"] = changed["session"].assign(event="CHANGED")
    real = pd.DataFrame.to_parquet

    def fail_on_entries(self, path, *a, **k):
        if str(path).endswith("entries.parquet"):
            raise OSError("disk full")
        return real(self, path, *a, **k)

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail_on_entries)
    with pytest.raises(OSError):
        write_tables(changed, out)
    monkeypatch.undo()
    assert published_dir(out) == first  # old generation still served, complete
    assert pd.read_parquet(first / "session.parquet").event[0] == "SPA FRANCORCHAMPS"
    assert not list(out.glob(".staging-*"))  # partial staging removed

    second = write_tables(changed, out)
    third = write_tables(changed, out)
    assert published_dir(out) == third
    assert sorted(p.name for p in out.glob("gen-*")) == [second.name, third.name]  # pruned


def test_failed_first_publish_leaves_nothing_discoverable(fake_api, tmp_path, monkeypatch):
    import pandas as pd

    from apex.processing.normalize import published_dir
    d = src.ingest_event("t", EVENT, root=tmp_path / "raw")
    tables = build_tables(d, "t", EVENT)

    def boom(*a, **k):
        raise OSError("boom")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", boom)
    with pytest.raises(OSError):
        write_tables(tables, tmp_path / "processed" / "t")
    assert published_dir(tmp_path / "processed" / "t") is None


def test_incomplete_table_set_is_refused(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    t = build_tables(d, "t", EVENT)
    del t["laps"]
    with pytest.raises(ValueError):
        write_tables(t, tmp_path / "processed" / "t")


# --- Finding #7: manifest durability --------------------------------------------------------

def test_truncated_manifest_is_recovered_by_refetching(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    (d / "manifest.json").write_text('{"session": {"endpo')
    fake_api.calls.clear()
    src.ingest_event("t", EVENT, root=tmp_path)  # no crash
    assert "/sessions/772/laps/1" in fake_api.calls  # nothing unverified was trusted
    assert len(list(d.glob("manifest.json.corrupt-*"))) == 1  # evidence kept
    build_tables(d, "t", EVENT)


def test_failed_manifest_write_keeps_previous_records(fake_api, tmp_path, monkeypatch):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    before = (d / "manifest.json").read_text()
    real = src._atomic_write

    def fail_manifest(path, data):
        if path.name == "manifest.json":
            raise OSError("disk full")
        return real(path, data)

    with monkeypatch.context() as patch:  # undo() would also remove fake_api and reach the real API
        patch.setattr(src, "_atomic_write", fail_manifest)
        with pytest.raises(OSError):
            src.ingest_event("t", EVENT, root=tmp_path, refresh=True)
    assert (d / "manifest.json").read_text() == before  # intact, still valid JSON
    src.ingest_event("t", EVENT, root=tmp_path)
    build_tables(d, "t", EVENT)


def test_data_replaced_without_manifest_update_is_refetched(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    (d / "results.json").write_bytes(b"[]")  # crash between data and manifest write
    fake_api.calls.clear()
    src.ingest_event("t", EVENT, root=tmp_path)
    assert "/sessions/772/results" in fake_api.calls


def test_manifest_hash_matches_bytes_on_disk(fake_api, tmp_path):
    import hashlib
    d = src.ingest_event("t", EVENT, root=tmp_path)
    man = json.loads((d / "manifest.json").read_text())
    for name, entry in man.items():
        if not name.startswith("_"):
            assert hashlib.sha256((d / f"{name}.json").read_bytes()).hexdigest() == entry["sha256"]


# --- Finding #8: cache identity -------------------------------------------------------------

def test_session_change_under_same_key_is_refused_then_refreshed(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    fake_api.race_id = 999
    with pytest.raises(src.RawDataError):
        src.ingest_event("t", EVENT, root=tmp_path)
    fake_api.calls.clear()
    src.ingest_event("t", EVENT, root=tmp_path, refresh=True)
    assert {"/sessions/999", "/sessions/999/results", "/sessions/999/laps/1"} <= set(fake_api.calls)
    assert not any(c.startswith("/sessions/772") for c in fake_api.calls)
    assert build_tables(d, "t", EVENT)["session"].session_id[0] == 999


def test_stale_file_from_other_session_is_not_reused(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    man = json.loads((d / "manifest.json").read_text())
    man["laps_1"]["endpoint"] = "/sessions/111/laps/1"  # cached from an older session
    (d / "manifest.json").write_text(json.dumps(man))
    fake_api.calls.clear()
    src.ingest_event("t", EVENT, root=tmp_path)
    assert fake_api.calls.count("/sessions/772/laps/1") == 1


def test_processing_refuses_config_that_does_not_match_raw(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    with pytest.raises(src.RawDataError):
        build_tables(d, "t", EVENT | {"event": "LE MANS"})


def test_interrupted_refresh_is_not_accepted_and_resumes(fake_api, tmp_path):
    d = src.ingest_event("t", EVENT, root=tmp_path)
    fake_api.fail["/sessions/772/laps/2"] = [OpenWECAuthError("x")]
    with pytest.raises(OpenWECAuthError):
        src.ingest_event("t", EVENT, root=tmp_path, refresh=True)
    with pytest.raises(src.RawDataError):
        build_tables(d, "t", EVENT)  # half-refreshed raw data is not processed
    fake_api.calls.clear()
    src.ingest_event("t", EVENT, root=tmp_path)  # plain re-run resumes the refresh
    # Car 2 is first in the results, so the refresh died before either car was refreshed;
    # session/results/race-control were refreshed and are not fetched again.
    data_calls = [c for c in fake_api.calls if c.startswith("/sessions/772")]
    assert data_calls == ["/sessions/772/laps/2", "/sessions/772/stints",
                          "/sessions/772/laps/1", "/sessions/772/stints"]
    build_tables(d, "t", EVENT)


# --- Remaining #2 and #5 through the real dashboard -----------------------------------------

def run_dashboard(fake_api, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    d = src.ingest_event("t", EVENT, root=tmp_path / "raw")
    write_tables(build_tables(d, "t", EVENT), tmp_path / "processed" / "t")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "processed")
    at = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    for choice in (["#1 "], ["#2 "], ["#1 ", "#2 "]):
        opts = at.sidebar.multiselect[0].options
        at.sidebar.multiselect[0].set_value([o for o in opts if o.startswith(tuple(choice))]).run()
        assert not at.exception, (choice, at.exception)
        at.checkbox[0].uncheck().run()  # unzoomed lap chart too
        assert not at.exception, (choice, at.exception)
    return at


def test_dashboard_with_all_null_lap_times(fake_api, tmp_path, monkeypatch):
    from conftest import make_laps
    for car in ("1", "2"):
        rows = make_laps(car, [100] * 4, pit_in={2})
        for r in rows:
            r["lap_time_s"] = None
        fake_api.laps[car] = rows
    run_dashboard(fake_api, tmp_path, monkeypatch)


def test_dashboard_with_unknown_pit_flag_after_entry(fake_api, tmp_path, monkeypatch):
    import copy

    import conftest
    rows = copy.deepcopy(conftest.CAR1)
    rows[5]["crossing_finish_in_pit"] = None  # out-lap after in-lap 5: status unknown
    fake_api.laps["1"] = rows
    run_dashboard(fake_api, tmp_path, monkeypatch)
