"""Phase 2.1 dataset build end-to-end on synthetic published events (mocked API, no network)."""

import json

import pandas as pd
import pytest
from conftest import EVENT, RESULTS, make_laps

from apex.ingestion import openwec_source as src
from apex.ml.build import build, content_hash, make_splits
from apex.processing.normalize import build_tables, published_dir, write_tables


def publish(fake_api, tmp_path, key, year, race_id, laps=None, refresh=False):
    fake_api.race_id = race_id
    if laps:
        fake_api.laps = laps
    ev = EVENT | {"year": year}
    d = src.ingest_event(key, ev, root=tmp_path / "raw", refresh=refresh)
    tables = build_tables(d, key, ev)
    tables["session"]["session_at"] = f"{year}-05-10 14:00:00+00"
    return write_tables(tables, tmp_path / "processed" / key)


@pytest.fixture
def two_events(fake_api, tmp_path):
    publish(fake_api, tmp_path, "old", 2024, 700)
    # Same car numbers, different session and lap times.
    publish(fake_api, tmp_path, "new", 2025, 772,
            {"1": make_laps("1", [200] * 8), "2": make_laps("2", [210] * 8)})
    cfg = tmp_path / "ml.yaml"
    cfg.write_text("version: t1\nevents:\n  old: train\n  new: test\n", "utf-8")
    return tmp_path, cfg


def run(tmp_path, cfg, **kw):
    return build(cfg, tmp_path / "processed", tmp_path / "ml", **kw)


def test_build_isolates_events_and_writes_manifest(two_events):
    tmp_path, cfg = two_events
    out = run(tmp_path, cfg)
    s = pd.read_parquet(out / "samples.parquet")
    assert dict(s.groupby("event_key").session_id.unique().map(list)) == {"old": [700], "new": [772]}
    assert s[s.event_key == "new"].green_car_median_s.dropna().between(200, 210).all()
    assert set(s[s.event_key == "old"].split) == {"train"}
    m = json.loads((out / "manifest.json").read_text("utf-8"))
    assert m["rows"] == len(s) and m["validation_errors"] == []
    assert m["inputs"]["old"]["generation"].startswith("gen-")
    assert m["content_sha256"] == content_hash(s)


def test_rebuild_is_reproducible_and_leaves_phase1_data_untouched(two_events):
    tmp_path, cfg = two_events
    gens = {k: published_dir(tmp_path / "processed" / k) for k in ["old", "new"]}
    snapshot = {p: p.read_bytes() for g in gens.values() for p in g.iterdir()}
    first = json.loads((run(tmp_path, cfg) / "manifest.json").read_text("utf-8"))
    second = json.loads((run(tmp_path, cfg) / "manifest.json").read_text("utf-8"))
    assert first == second
    assert {p: p.read_bytes() for p in snapshot} == snapshot
    assert {k: published_dir(tmp_path / "processed" / k) for k in gens} == gens


def test_changed_content_is_not_silently_overwritten(two_events, fake_api):
    tmp_path, cfg = two_events
    run(tmp_path, cfg)
    publish(fake_api, tmp_path, "new", 2025, 772, {"1": make_laps("1", [300] * 8),
                                                   "2": make_laps("2", [310] * 8)}, refresh=True)
    with pytest.raises(FileExistsError):
        run(tmp_path, cfg)
    assert run(tmp_path, cfg, overwrite=True).exists()


def test_unpublished_event_is_refused(two_events):
    tmp_path, cfg = two_events
    cfg.write_text("version: t1\nevents:\n  old: train\n  missing: test\n", "utf-8")
    with pytest.raises(FileNotFoundError):
        run(tmp_path, cfg)


def test_splits_must_be_chronological_and_folds_exclude_test():
    start = {"a": "2024-01", "b": "2024-06", "c": "2025-01", "d": "2025-06"}
    sp = make_splits({"a": "train", "b": "train", "c": "validation", "d": "test"}, start)
    assert sp["replay_folds"] == [{"fold": 1, "train": ["a"], "evaluate": "b"},
                                  {"fold": 2, "train": ["a", "b"], "evaluate": "c"}]
    assert sp["final_test"] == {"train": ["a", "b", "c"], "evaluate": ["d"]}
    with pytest.raises(ValueError, match="chronological"):
        make_splits({"a": "test", "b": "train"}, start)


def test_results_without_drivers_do_not_break_processing(fake_api, tmp_path, monkeypatch):
    # Seen live: WEC 2024 Spa lists no drivers in its classification.
    fake_api_results = [r | {"drivers": []} for r in RESULTS]
    orig = fake_api.__class__.__call__

    def call(self, path, params=None):
        return fake_api_results if path.endswith("/results") else orig(self, path, params)

    monkeypatch.setattr(fake_api.__class__, "__call__", call)
    d = src.ingest_event("t", EVENT, root=tmp_path)
    t = build_tables(d, "t", EVENT)
    assert t["drivers"].empty and "full_name" in t["drivers"]
    assert "drivers_unavailable" in set(t["quality"].check)
    assert t["laps"].driver_id.isna().all() and len(t["laps"]) == 20


# --- Phase 2.1 review fixes -------------------------------------------------------------------

def test_same_source_session_under_two_event_keys_is_refused(fake_api, tmp_path):
    """Review #5: an alias of the train race must not become the test race."""
    publish(fake_api, tmp_path, "race", 2024, 700)
    publish(fake_api, tmp_path, "race_copy", 2024, 700)
    cfg = tmp_path / "ml.yaml"
    cfg.write_text("version: t1\nevents:\n  race: train\n  race_copy: test\n", "utf-8")
    with pytest.raises(ValueError, match="same source session"):
        run(tmp_path, cfg)
    assert not (tmp_path / "ml" / "t1").exists()


def test_manifest_records_source_environment_and_raw_identity(two_events):
    """Review #3: the base commit alone is not presented as the build identity."""
    import hashlib

    from apex.config import ROOT
    from apex.ml.build import SOURCE_FILES

    tmp_path, cfg = two_events
    m = json.loads((run(tmp_path, cfg) / "manifest.json").read_text("utf-8"))
    p = m["provenance"]
    assert "code_commit" not in m
    assert set(p["source_sha256"]) == set(SOURCE_FILES)
    assert p["source_sha256"]["src/apex/ml/dataset.py"] == hashlib.sha256(
        (ROOT / "src/apex/ml/dataset.py").read_bytes()).hexdigest()
    assert set(p["git"]) == {"head", "source_clean_at_head", "source_changes"}
    if p["git"]["source_changes"]:
        assert p["git"]["source_clean_at_head"] is False
    assert p["environment"]["packages"]["pandas"] == pd.__version__
    raw = tmp_path / "raw" / "old" / "manifest.json"
    assert p["raw_manifest_sha256"]["old"] == hashlib.sha256(raw.read_bytes()).hexdigest()


@pytest.mark.parametrize("damage", ["corrupt_value", "drop_samples", "edit_splits", "edit_manifest",
                                    "rename_column"])
def test_existing_output_is_verified_before_being_accepted(two_events, damage):
    """Review #4: a no-op rebuild must not vouch for modified or missing files."""
    tmp_path, cfg = two_events
    out = run(tmp_path, cfg)
    if damage == "corrupt_value":
        s = pd.read_parquet(out / "samples.parquet")
        s.loc[0, "last_lap_s"] = 123456
        s.to_parquet(out / "samples.parquet", index=False)
    elif damage == "rename_column":  # same values, so the content hash cannot see it
        s = pd.read_parquet(out / "samples.parquet")
        s.rename(columns={"last_lap_s": "lap_s"}).to_parquet(out / "samples.parquet", index=False)
    elif damage == "drop_samples":
        (out / "samples.parquet").unlink()
    else:
        f = out / ("splits.json" if damage == "edit_splits" else "manifest.json")
        d = json.loads(f.read_text("utf-8"))
        d["final_test" if damage == "edit_splits" else "features"] = []
        f.write_text(json.dumps(d), "utf-8")
    with pytest.raises(FileExistsError, match="not this build"):
        run(tmp_path, cfg)
    run(tmp_path, cfg, overwrite=True)
    assert run(tmp_path, cfg) == out  # repaired output verifies again


def test_only_the_git_block_may_differ_on_a_verified_rebuild(two_events):
    """Committing unchanged code changes git.head; that alone must not invalidate a build."""
    tmp_path, cfg = two_events
    out = run(tmp_path, cfg)
    f = out / "manifest.json"
    m = json.loads(f.read_text("utf-8"))
    m["provenance"]["git"] = {"head": "0" * 40, "source_clean_at_head": True, "source_changes": []}
    f.write_text(json.dumps(m), "utf-8")
    assert run(tmp_path, cfg) == out
