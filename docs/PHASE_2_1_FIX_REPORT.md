# Phase 2.1 — Review fixes

Date: 2026-11-05. Input: [PHASE_2_1_CODE_REVIEW_REPORT.md](PHASE_2_1_CODE_REVIEW_REPORT.md)
(verdict PASS_WITH_CONDITIONS, findings 1–5, all Medium). Scope: those five findings only. No
model trained, no Phase 2.2 work, no dashboard change, nothing committed or pushed.

**Result: all five findings resolved and verified.** Current dataset: **v2**. `v1` is kept
byte-for-byte unchanged (sha256 of its three files checked before and after). Raw data is unchanged
(aggregate hash of the 2024 raw files identical before and after).

## Summary

| # | Finding | Status | Changes samples? |
|---|---|---|---|
| 1 | Race-wide replay ordered by elapsed time breaks across the 2024 Spa suspension | **Resolved** | adds column `replay_seq` |
| 2 | Casing-only duplicates exclude car #777 from evaluation | **Resolved** | +243 eligible rows (all #777) |
| 3 | Manifest commit does not identify the code that built the dataset | **Resolved** | manifest only |
| 4 | Existing output accepted without verifying its files | **Resolved** | no |
| 5 | Same source session allowed under two event keys / splits | **Resolved** | no (guardrail) |

Method for each finding: reproduce on the unfixed code (script run against temp copies, never the
real output), fix, add a regression test, then re-inject the original bug into the code and
confirm the new test fails (mutation check), then restore.

| Mutation re-injected | Regression test result |
|---|---|
| #1 replay sorted by `prediction_elapsed_s` | CAUGHT (1 failed) |
| #2 duplicate compared with raw equality | CAUGHT (1 failed) |
| #3 manifest records only `code_commit` | CAUGHT (1 failed) |
| #4 accept output when manifest hash matches | CAUGHT (4 failed) |
| #5 session-identity check removed | CAUGHT (1 failed) |

## Finding 1 — chronological replay across a suspension

- **Reproduced:** v1, Spa 2024 sorted by `prediction_elapsed_s`: largest wall-clock step
  −6 977.173 s (a post-restart crossing ordered before a pre-suspension one).
- **Root cause:** the source race elapsed time does not run like a wall clock through a red flag
  (#27 laps 88→89: +268.9 s elapsed, +7 255.0 s clock), and the amount differs per car. The
  report presented elapsed order as race replay order.
- **Fix:** new column `replay_seq` (`src/apex/ml/dataset.py`, `replay_seq()`): position by
  validated wall-clock crossing time `prediction_time_of_day_s` (already midnight-unwrapped by
  Phase 1), ties by car then lap. Ambiguity is explicit, never guessed:
  - no clock on the row → null;
  - a car's clock not strictly increasing → null for that whole car;
  - cars' first crossings more than 1 h apart (unwrapping could disagree) → null for the event.

  `validate_samples` now rejects a `replay_seq` that contradicts the clock or reorders a car's
  laps. `prediction_elapsed_s` is kept (still a valid per-car feature) and re-documented as source
  race time. `splits.json` rules state: replay by `replay_seq`, never by elapsed.
- **Changed files:** `src/apex/ml/dataset.py`, `src/apex/ml/build.py` (rule text),
  `docs/ML_DATA_DICTIONARY.md`, `docs/PHASE_2_1_IMPLEMENTATION_REPORT.md`.
- **Tests:** `test_replay_follows_wall_clock_across_a_suspension_not_elapsed_time` (synthetic
  suspension where a post-restart crossing has a smaller elapsed time than another car's
  pre-stop crossing, as #91/#777 at Spa 2024), `test_replay_position_is_withheld_when_the_clock_is_missing_or_ambiguous`,
  `test_validation_rejects_a_replay_order_that_contradicts_the_clock`.
- **Evidence:** v2, every event ordered by `replay_seq`: smallest clock step ≥ 0 (Spa 2024:
  +0.001 s); 0 null `replay_seq` in the pilot (all clocks valid).
- **Limitations:** `replay_seq` is an ordering column computed over the whole event, not a feature.
  The crossing clock is when a lap ended, not when the data was delivered; publication latency
  cannot be established from completed-race exports. Session time-zone remains unverified (does
  not affect ordering within an event).

## Finding 2 — casing-only duplicates exclude #777

- **Reproduced:** v1 eligible rows for #777: Imola 2024 = 0, Spa 2024 = 0.
- **Root cause:** Phase 1 `validate_laps` compared duplicate rows with raw equality. The source
  serves each #777 lap twice, differing only in `Clément Mateu` / `Clément MATEU`, so all 314
  duplicates were logged as `warning` conflicts. Any warning on a target lap makes it ineligible.
  The rest of the pipeline already compared driver names normalized; dedup did not.
- **Fix:** one shared `norm_name()` in `src/apex/processing/normalize.py`, used for duplicate
  comparison, the lap→driver-id join, and the ML `driver_key` (`dataset.driver_key = norm_name`).
  Duplicates equal after normalization → `info` "differs only in driver-name casing/spacing";
  any other difference (lap time, a different driver, …) → `warning` "conflicting duplicate", as
  before. The first copy is still kept; no source value is rewritten.
- **Changed files:** `src/apex/processing/normalize.py`, `src/apex/ml/dataset.py`,
  `docs/DATA_DICTIONARY.md`. Phase 1 tables of the two 2024 events were rebuilt **offline from
  unchanged raw files** (`scripts/ingest.py wec_2024_imola_race wec_2024_spa_race --offline`):
  new generations `gen-20261105T100149443298-630d92` (Imola) and
  `gen-20261105T100150098207-27f6bc` (Spa). Lap counts unchanged (3 056 / 2 049); quality now
  shows `duplicate_lap` 184 / 130 as `info`. Spa 2025 was not rebuilt (no duplicates); its
  `CURRENT` is unchanged.
- **Tests:** `test_duplicate_differing_only_in_driver_casing_is_not_a_conflict` (casing/spacing →
  info; different driver → warning; first copy kept). Existing
  `test_duplicates_are_dropped_once_and_logged` still passes (lap-time conflict → warning).
- **Evidence:** v1→v2 sample-by-sample comparison: identical `sample_id` set; all feature values
  identical; only `target_quality_issue` (311 rows) and `eval_eligible` (243 rows) differ, all for
  #777 and all false→true. #777 eligible: Imola 2024 0→147, Spa 2024 0→96.
- **Limitations:** #777 source stints remain doubled (`stint_count_mismatch` warning, car-level, not
  affecting eligibility). Normalization ignores case and spacing only; accents or spelling variants
  are still treated as different drivers.

## Finding 3 — implementation provenance

- **Reproduced:** v1 manifest has only `code_commit` = `60d56e2…`, a commit that contains no ML
  code.
- **Root cause:** the build recorded `git rev-parse HEAD` and presented it as the code identity,
  regardless of uncommitted or untracked source.
- **Fix:** `code_commit` replaced by `provenance` (`src/apex/ml/build.py`, `provenance()`):
  - `source_sha256` of every file that determines the samples (ML code, Phase 1 `normalize.py`,
    `config.py`, build script, `pyproject.toml`, `uv.lock`);
  - `git.head` plus `git.source_clean_at_head` and `git.source_changes`, so a base commit is never
    presented as the implementation;
  - Python and package versions;
  - sha256 of each event's raw `manifest.json`, pinning the mutable raw provenance.
- **Changed files:** `src/apex/ml/build.py`, `docs/ML_DATA_DICTIONARY.md`.
- **Tests:** `test_manifest_records_source_environment_and_raw_identity`.
- **Evidence (v2):** `git.head` = `60d56e2…`, `source_clean_at_head` = **false**,
  `source_changes` lists `normalize.py` (modified) and `build_ml_dataset.py`, `ml/build.py`,
  `ml/dataset.py` (untracked). Python 3.11.16; pandas 3.1.0, numpy 2.4.6, pyarrow 26.0.1,
  pyyaml 6.0.3, openwec 0.3.0. Raw manifests pinned for all 4 events.
- **Limitations:** until the code is committed, `source_sha256` (not git) is the only identity;
  file hashes identify the code but cannot restore it. Committing it makes `source_clean_at_head`
  true on the next build. Raw manifests are pinned by hash, not copied.

## Finding 4 — existing output trusted without verification

- **Reproduced:** temp build, `last_lap_s` of row 0 changed to 123456 in `samples.parquet`, manifest
  left as is; rebuild returned success with the corrupt value still present.
- **Root cause:** the no-op path compared the *new* content hash with the hash *written in the old
  manifest* and never read the stored files.
- **Fix:** `verify_existing()` in `src/apex/ml/build.py`. An existing version is accepted only if
  all three files exist, the stored samples hash to the recorded `content_sha256`, `splits.json`
  equals the new splits, and every manifest field except `provenance.git` equals the new one
  (so committing unchanged code does not invalidate a build). Otherwise the build stops and lists
  every problem; `--overwrite` or a new `version` is required.
- **Changed files:** `src/apex/ml/build.py`.
- **Tests:** `test_existing_output_is_verified_before_being_accepted` (corrupt value, missing
  samples, edited splits, edited manifest → refused; `--overwrite` repairs; repaired output
  verifies), `test_only_the_git_block_may_differ_on_a_verified_rebuild`. Existing
  `test_changed_content_is_not_silently_overwritten` still passes.
- **Evidence:** the reproduction script now gets `FileExistsError: … samples.parquet does not
  match the hash in its manifest (modified or corrupt)`. Real v2 rebuilt twice → verified, same
  `content_sha256`.
- **Limitations:** `--overwrite` replaces the directory with remove-then-rename, which is not atomic
  (noted by the review, outside these five findings). One writer at a time is assumed.

## Finding 5 — session identity across event keys

- **Reproduced:** Imola 2024 published under two keys, one assigned train and one test; the build
  succeeded with session 672 in both splits.
- **Root cause:** isolation was checked per event key (one session per key) but never per session
  (one key per session).
- **Fix:** the build reads `(series, year, session_id)` from each event's session table and refuses
  a second event key with the same identity, naming both keys and their splits. The identity is
  recorded per event in the manifest (`inputs.<event>.session`). `validate_samples` also rejects one
  `session_id` under several event keys.
- **Changed files:** `src/apex/ml/build.py`, `src/apex/ml/dataset.py`.
- **Tests:** `test_same_source_session_under_two_event_keys_is_refused` (build level, nothing
  written), `test_validation_rejects_one_session_under_two_event_keys` (sample level).
- **Evidence:** reproduction now gets `ValueError: alias_race (test) and wec_2024_imola_race (train)
  are the same source session ('WEC', 2024, 672)`. v2 sessions: 672, 682, 762, 772, one key each.
- **Limitations:** the check covers identical source sessions. It cannot detect two *different*
  sessions that hold copied data, which the source does not indicate.

## Dataset versions

| Event | Split | Samples v1 | Samples v2 | Eligible v1 | Eligible v2 |
|---|---|---:|---:|---:|---:|
| wec_2024_imola_race | train | 3 038 | 3 038 | 2 305 | **2 452** |
| wec_2024_spa_race | train | 2 031 | 2 031 | 1 371 | **1 467** |
| wec_2025_imola_race | validation | 3 221 | 3 221 | 2 714 | 2 714 |
| wec_2025_spa_race | test | 2 149 | 2 149 | 1 663 | 1 663 |
| **Total** | | **10 439** | **10 439** | **8 053** | **8 296** |

By split (v2): train 5 069 rows / 3 919 eligible; validation 3 221 / 2 714; test 2 149 / 1 663.

- v1 `content_sha256` `3e736de6…9e63059`, files unchanged.
- v2 `content_sha256` `38fa721ad5dd080ec8e367f067a410b0df85d24326312ad575c38e5dd2ae79d3`,
  identical on rebuild.
- **Schema change v1→v2:** + `replay_seq` (Int64, nullable, identifier/ordering group; 39 columns).
  No feature added, removed or changed.
- **Manifest change:** `code_commit` → `provenance`; + `inputs.<event>.session`.
- **splits.json change:** + replay rule (order by `replay_seq`, not elapsed).
- **Config:** `configs/ml_dataset.yaml` `version: v2`.
- **Phase 1 change:** `duplicate_lap` severity for casing-only duplicates (`warning` → `info`);
  2024 events republished from raw.

## Verification

```bash
uv run python <scratch>/repro.py                  # before: all 5 reproduced
uv run python scripts/ingest.py wec_2024_imola_race wec_2024_spa_race --offline
uv run python scripts/build_ml_dataset.py --overwrite   # v2 (replaced only v2, built this session)
uv run python scripts/build_ml_dataset.py                # verified, same content_sha256
uv run python <scratch>/repro_v2.py               # after: all 5 resolved
uv run python <scratch>/mutate.py                 # every regression test catches its bug
uv run pytest && uv run ruff check .
```

| Check | Result |
|---|---|
| `uv run pytest` | **121 passed** (93 Phase 1 incl. 1 new, 28 Phase 2.1 incl. 11 new) |
| `uv run ruff check .` | all checks passed |
| Reproducibility | v2 rebuild verified, identical hash |
| v1 preserved | sha256 of `manifest.json`, `samples.parquet`, `splits.json` unchanged |
| Raw data preserved | 2024 raw aggregate hash identical before/after |
| Phase 1 compatibility | Phase 1 tests pass; dashboard headless on all 4 events: 0 exceptions, 0 errors, 5 charts each; Spa 2025 `CURRENT` unchanged |

All five findings are resolved. No new limitations beyond those listed per finding.
