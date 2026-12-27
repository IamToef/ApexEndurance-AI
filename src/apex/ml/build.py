"""Build a versioned ML dataset from published Phase 1 generations (read-only on them)."""

import hashlib
import itertools
import json
import shutil
import subprocess
import sys
from importlib.metadata import version as pkg_version
from pathlib import Path

import pandas as pd
import yaml

from apex.config import PROCESSED_DIR, ROOT
from apex.ml.dataset import COLUMNS, FEATURE_COLUMNS, build_samples, validate_samples
from apex.processing.normalize import published_dir

ML_CONFIG = ROOT / "configs" / "ml_dataset.yaml"
ML_DIR = ROOT / "data" / "ml"
INPUT_TABLES = ["session", "entries", "laps", "quality"]
SPLITS = ["train", "validation", "test"]
# Code and environment that determine the samples (Phase 1 tables are pinned by input hashes).
SOURCE_FILES = ["src/apex/ml/dataset.py", "src/apex/ml/build.py", "src/apex/processing/normalize.py",
                "src/apex/config.py", "scripts/build_ml_dataset.py", "pyproject.toml", "uv.lock"]
PACKAGES = ["pandas", "numpy", "pyarrow", "pyyaml", "openwec"]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def content_hash(df: pd.DataFrame) -> str:
    """Hash of the values, independent of parquet writer metadata."""
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=False).values.tobytes()).hexdigest()


def make_splits(event_split: dict[str, str], start: dict[str, str]) -> dict:
    """Event-grouped chronological splits + rolling-origin replay folds (test excluded)."""
    order = sorted(event_split, key=lambda e: start[e])
    rank = {s: i for i, s in enumerate(SPLITS)}
    for a, b in itertools.pairwise(order):
        if rank[event_split[a]] > rank[event_split[b]]:
            raise ValueError(f"splits not chronological: {a} ({event_split[a]}) starts before "
                             f"{b} ({event_split[b]})")
    dev = [e for e in order if event_split[e] != "test"]
    return {
        "split_by": "event (whole race sessions), ordered by session start",
        "events": {e: {"split": event_split[e], "session_at": start[e]} for e in order},
        "splits": {s: [e for e in order if event_split[e] == s] for s in SPLITS},
        "replay_folds": [{"fold": k, "train": dev[:k], "evaluate": dev[k]}
                         for k in range(1, len(dev))],
        "final_test": {"train": dev, "evaluate": [e for e in order if event_split[e] == "test"]},
        "rules": ["fit preprocessing and models on 'train' of a fold only",
                  "never tune or select on the test event",
                  "evaluate only rows with eval_eligible = true; features are usable for all rows",
                  ("race-wide replay: order rows by replay_seq (validated wall clock); rows with "
                   "null replay_seq have no trusted clock. prediction_elapsed_s is source race "
                   "time and does not advance through suspensions: never order across cars by it")],
    }


def _git(*args) -> str | None:
    try:
        r = subprocess.run(["git", *args], check=False, capture_output=True, text=True, cwd=ROOT)
    except OSError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def provenance(processed: Path, events: list[str]) -> dict:
    """Identity of the code, environment and raw sources behind a build.

    `git.head` is only the checked-out commit. Whether that commit really contains the code that
    ran is `git.source_clean_at_head`; if false, `source_sha256` is the identity to trust.
    """
    head = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain", "--untracked-files=all", "--", *SOURCE_FILES)
    raw = processed.parent / "raw"
    return {
        "source_sha256": {f: _sha(ROOT / f) if (ROOT / f).exists() else None for f in SOURCE_FILES},
        "git": {"head": head, "source_clean_at_head": head is not None and status == "",
                "source_changes": status.splitlines() if status else []},
        "environment": {"python": sys.version.split()[0],
                        "packages": {p: pkg_version(p) for p in PACKAGES}},
        # Raw manifests are rewritten by later fetches; pin the ones these inputs came from.
        "raw_manifest_sha256": {ev: _sha(raw / ev / "manifest.json")
                                if (raw / ev / "manifest.json").exists() else None for ev in events},
    }


def _comparable(manifest: dict) -> dict:
    """Manifest without the git block: committing unchanged code must not invalidate a build."""
    m = json.loads(json.dumps(manifest))
    m.get("provenance", {}).pop("git", None)
    return m


def verify_existing(out: Path, manifest: dict, splits: dict) -> list[str]:
    """Why an existing output must not be accepted as this build (empty list = identical)."""
    files = ["samples.parquet", "splits.json", "manifest.json"]
    missing = [f for f in files if not (out / f).exists()]
    if missing:
        return [f"missing {missing}"]
    problems = []
    stored = json.loads((out / "manifest.json").read_text("utf-8"))
    samples = pd.read_parquet(out / "samples.parquet")
    if list(samples.columns) != [*COLUMNS, "split"]:  # the content hash ignores column names
        problems.append("samples.parquet columns differ from the current schema")
    actual = content_hash(samples)
    if actual != stored.get("content_sha256"):
        problems.append("samples.parquet does not match the hash in its manifest (modified or corrupt)")
    if json.loads((out / "splits.json").read_text("utf-8")) != splits:
        problems.append("splits.json differs")
    old, new = _comparable(stored), _comparable(manifest)
    problems += [f"manifest field '{k}' differs" for k in sorted(old.keys() | new.keys())
                 if old.get(k) != new.get(k)]
    return problems


def build(config_path: Path = ML_CONFIG, processed: Path = PROCESSED_DIR, out_root: Path = ML_DIR,
          overwrite: bool = False) -> Path:
    cfg = yaml.safe_load(config_path.read_text("utf-8"))
    event_split = cfg["events"]
    bad = {e: s for e, s in event_split.items() if s not in SPLITS}
    if bad:
        raise ValueError(f"unknown split names {bad}; use {SPLITS}")

    frames, inputs, start, sessions = [], {}, {}, {}
    for ev in event_split:
        gen = published_dir(processed / ev)
        if gen is None:
            raise FileNotFoundError(f"{ev}: no published generation. Run "
                                    f"`uv run python scripts/ingest.py {ev}` first.")
        t = {name: pd.read_parquet(gen / f"{name}.parquet") for name in INPUT_TABLES}
        if t["session"].event_key.iloc[0] != ev:
            raise ValueError(f"{gen} holds {t['session'].event_key.iloc[0]}, not {ev}")
        ss = t["session"].iloc[0]
        ident = (str(ss.series), int(ss.year), int(ss.session_id))
        if ident in sessions:  # the same race under two keys would cross splits unnoticed
            other = sessions[ident]
            raise ValueError(f"{ev} ({event_split[ev]}) and {other} ({event_split[other]}) are the "
                             f"same source session {ident}; list each session only once")
        sessions[ident] = ev
        start[ev] = str(ss.session_at)
        inputs[ev] = {"session": list(ident), "generation": gen.name,
                      "sha256": {n: _sha(gen / f"{n}.parquet") for n in INPUT_TABLES}}
        frames.append(build_samples(t["laps"], t["entries"], t["session"], t["quality"]))

    samples = pd.concat(frames, ignore_index=True).sort_values(
        ["event_key", "car_number", "lap_number"], ignore_index=True)
    samples = samples.assign(split=samples.event_key.map(event_split))[[*COLUMNS, "split"]]
    errors = validate_samples(samples)
    if errors:
        raise ValueError("dataset validation failed: " + "; ".join(errors))
    splits = make_splits(event_split, start)

    manifest = {
        "version": cfg["version"],
        "task": "predict target_lap_time_s (lap n) at the line crossing that ends lap n-1",
        "content_sha256": content_hash(samples),
        "config_sha256": _sha(config_path),
        "provenance": provenance(processed, list(event_split)),
        "inputs": inputs,
        "rows": len(samples),
        "by_event": {ev: {"rows": len(g), "eval_eligible": int(g.eval_eligible.sum()),
                          "cars": int(g.car_number.nunique())}
                     for ev, g in samples.groupby("event_key")},
        "by_split": {s: {"rows": int((samples.split == s).sum()),
                         "eval_eligible": int((samples.eval_eligible & (samples.split == s)).sum())}
                     for s in SPLITS},
        "features": FEATURE_COLUMNS,
        "validation_errors": errors,
    }

    out = out_root / cfg["version"]
    if out.exists():
        problems = verify_existing(out, manifest, splits)
        if not problems:
            return out  # verified identical: files, splits and manifest; leave them as they are
        if not overwrite:
            raise FileExistsError(f"{out} exists but is not this build: {'; '.join(problems)}. "
                                  "Bump `version` in the config, or pass --overwrite.")
    stage = out_root / f".staging-{cfg['version']}"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    samples.to_parquet(stage / "samples.parquet", index=False)
    (stage / "splits.json").write_text(json.dumps(splits, indent=1), "utf-8")
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=1), "utf-8")
    shutil.rmtree(out, ignore_errors=True)
    stage.rename(out)
    return out
