# Phase 2.1 — ML Data Preparation: implementation report

> **Superseded in part.** An independent review found five Medium issues, fixed in
> [PHASE_2_1_FIX_REPORT.md](PHASE_2_1_FIX_REPORT.md). Current dataset is **v2**. Statements below
> about `v1`, #777 eligibility, `code_commit` and elapsed-time replay describe the original build.

Date: 2026-11-05. Base: `v0.1.0` (commit `60d56e2`). No model was trained; no dashboard feature,
Phase 2.2 work, secret or data file was added to git.

## Status

| Task | Status | Evidence |
|---|---|---|
| 1. Repository inspection | **Completed** | Phase 1 is already per-event (`data/raw/<key>`, `data/processed/<key>/gen-*`), so ingestion/processing were reused, not rewritten. 92 tests passed before changes |
| 2. OpenWEC data discovery | **Verified** for event/session ids (16 races); **Partial** for lap data (verified on 4 pilot events only) | [ML_DATA_AVAILABILITY.md](ML_DATA_AVAILABILITY.md) |
| 3. Multi-race pipeline | **Completed, verified** on 3 new events + existing Spa 2025 | `scripts/ingest.py` takes several events, `--skip-existing`; Spa 2025 `CURRENT` unchanged |
| 4. ML dataset definition | **Completed** | [ML_DATA_DICTIONARY.md](ML_DATA_DICTIONARY.md), `src/apex/ml/dataset.py` |
| 5. Dataset validation | **Completed, verified** | 17 new tests incl. leakage audit on synthetic + real data; build-time `validate_samples` reports 0 errors |
| 6. Split design | **Completed** (design only, nothing trained) | `configs/ml_dataset.yaml`, `data/ml/v1/splits.json` |
| Phase 1 compatibility | **Verified** | 92 original tests pass; dashboard runs headless on all 4 events (0 exceptions) |

## What changed

| File | Change |
|---|---|
| `configs/events.yaml` | + `wec_2024_imola_race`, `wec_2024_spa_race`, `wec_2025_imola_race` |
| `scripts/ingest.py` | several event keys per run; `--skip-existing`; one failing event no longer stops the others |
| `scripts/discover_events.py` | new, read-only: lists race sessions and prints `events.yaml` entries (expansion command) |
| `src/apex/processing/normalize.py` | **bug fix found by the pilot**: a classification with no drivers (2024 Spa) crashed `build_tables`; now an empty `drivers` table with schema + `drivers_unavailable` warning |
| `src/apex/ml/dataset.py` | new: `features_at`, `build_samples`, `validate_samples` |
| `src/apex/ml/build.py`, `scripts/build_ml_dataset.py`, `configs/ml_dataset.yaml` | new: versioned build, manifest, splits |
| `tests/unit/test_ml_dataset.py`, `tests/integration/test_ml_pipeline.py` | new: 11 + 6 tests |
| `.gitignore` | + `data/ml/` |
| docs | this report, ML data dictionary, availability/provenance report, README section |

## Ingested events

Each event: 3 session-level files + lap and stint file per LMGT3 car = 39 raw files.

| Event | Session | LMGT3 cars | Laps (processed) | Notable quality findings | Focus cars found |
|---|---|---|---|---|---|
| wec_2024_imola_race | 672 | 18 | 3 056 | 184 duplicate laps (#777, source), 332 slow-unexplained | #81, #82 |
| wec_2024_spa_race | 682 | 18 | 2 049 | no drivers in classification; red flag lap ~88–89 (14 elapsed + 14 sector warnings); 130 duplicates (#777) | #81, #82 |
| wec_2025_imola_race | 762 | 18 | 3 239 | 28 slow-unexplained, none else | #33, #81 |
| wec_2025_spa_race (Phase 1, untouched) | 772 | 18 | 2 167 | as in Phase 1 | #33, #81 |

## Dataset `v1`

`content_sha256 3e736de6e94f68ab97fe02c4ecaa3f790bd390528c758bd852f7c16cc9e63059` — identical on
rebuild.

| Event | Split | Samples | eval_eligible |
|---|---|---|---|
| wec_2024_imola_race | train | 3 038 | 2 305 |
| wec_2024_spa_race | train | 2 031 | 1 371 |
| wec_2025_imola_race | validation | 3 221 | 2 714 |
| wec_2025_spa_race | test (reserved) | 2 149 | 1 663 |
| **Total** | | **10 439** | **8 053** |

Of the eligible rows, 412 are also `target_slow_retrospective`. Eligible target median: Imola
≈ 105.3–105.5 s, Spa ≈ 142.9–146.0 s, so circuit must be a feature or the target normalized
per circuit (decision for Phase 2.2). Null rates on eligible rows: `driver_id` 17 % (all 2024 Spa,
use `driver_key`), `green_last5_median_s` 0.9 %, `green_driver_median_s` 2.4 %.

Schema and target: see [ML_DATA_DICTIONARY.md](ML_DATA_DICTIONARY.md).

## Temporal leakage prevention

1. **Structural.** `build_samples` calls `features_at(recs[:i])`: the feature function receives a
   list holding only laps 1..n−1. It cannot see lap n or later.
2. **History labels are point-in-time.** Only Phase 1 columns decided by a lap and the lap before it
   are read (`lap_type`, `track_status`, `is_in_lap`). The whole-race `is_clean_lap` /
   `is_slow_unexplained` (median over the full race) are never features; the latter appears only
   as the retrospective label `target_slow_retrospective`.
3. **Only trailing windows** (last 3 / 5 green laps, expanding medians). No centered windows, no
   full-stint statistics, no final results, fastest laps, source stints or race-control periods.
4. **Retrospective labels are separated** (`eval_eligible`, `target_*`) and documented as
   selection-only. The forecast is conditional on lap n being green.
5. **Audit test.** For many cut points k, every observation of laps ≥ k (time, flag, pit flag,
   driver) is randomly changed, the laps are re-classified from scratch with Phase 1
   `classify_laps`, and features of all samples with lap ≤ k must be bit-identical. Run on
   synthetic cars and on real Spa 2025 #33/#81. **The audit was itself tested:** feeding lap n to
   `features_at` (a deliberate leak) makes both audit tests fail. An earlier version of the audit
   only mutated laps > k and missed that leak; it was fixed before this report.
6. **No preprocessing statistics are fitted** in this phase. Rule recorded in `splits.json`: fit
   only on a fold's train events.

## Splits and evaluation protocol

Split unit = whole race session; order = session start; the build refuses a non-chronological
assignment.

- **Train:** 2024 Imola, 2024 Spa. **Validation:** 2025 Imola. **Test (reserved):** 2025 Spa.
- **Replay folds (rolling origin, test excluded):** fold 1 train {2024 Imola} → evaluate 2024 Spa;
  fold 2 train {2024 Imola, 2024 Spa} → evaluate 2025 Imola.
- **Final test:** train on all three → evaluate 2025 Spa once, after model choices are frozen.
- **Within-race replay:** order by `replay_seq` (validated wall clock, added in the fix round).
  Ordering by `prediction_elapsed_s` is wrong across a suspension (review finding 1).

## Validation results

Build-time `validate_samples` on v1: **0 errors** (unique `sample_id` and (event, car, lap);
targets > 0; one session per event; ids consistent; lap and prediction-time order per car;
history counters consistent).

| # | Requirement | Test(s) |
|---|---|---|
| 1 | Event / session isolation | `test_events_are_isolated_even_with_the_same_car_numbers`, `test_build_isolates_events_and_writes_manifest` |
| 2 | Duplicate samples | `test_validation_catches_duplicates_disorder_and_mixed_sessions` |
| 3 | Missing / invalid timing | `test_missing_lap_time_is_never_a_target_and_is_nan_as_a_feature`, `test_missing_lap_drops_the_sample_after_the_gap_but_keeps_stint_offsets`, `test_results_without_drivers_do_not_break_processing` |
| 4 | Target / feature consistency | `test_target_is_lap_n_and_features_come_from_lap_n_minus_1` |
| 5 | Chronological order | validation test above; `test_splits_must_be_chronological_and_folds_exclude_test` |
| 6 | Future leakage | `test_leakage_audit_future_changes_never_alter_earlier_features`, `test_leakage_audit_on_real_published_data` |
| 7 | Stints and missing laps | `test_stint_position_and_driver_after_a_stop`, gap test above |
| 8 | Pit and caution | `test_pit_and_caution_laps_are_not_eval_targets_nor_green_history`, `test_quality_issue_on_target_lap_makes_it_ineligible` |
| 9 | Reproducibility | `test_rebuild_is_reproducible_and_leaves_phase1_data_untouched`, `test_changed_content_is_not_silently_overwritten` |
| 10 | Phase 1 compatibility | all 92 Phase 1 tests; `test_unpublished_event_is_refused`; headless dashboard on 4 real events |

**Test run:** `uv run pytest` → **109 passed** (92 Phase 1 + 17 new). `uv run ruff check .` → all
checks passed.

## Commands executed

```bash
uv run pytest                                              # baseline: 92 passed
uv run python scripts/discover_events.py --check-laps      # 16 race sessions
uv run python scripts/ingest.py wec_2025_spa_race wec_2024_imola_race wec_2024_spa_race \
    wec_2025_imola_race --skip-existing                    # Spa 2025 skipped; 2024 Spa crashed (no drivers)
uv run python scripts/ingest.py wec_2024_spa_race wec_2025_imola_race --skip-existing   # after the fix
uv run python scripts/build_ml_dataset.py --overwrite      # replaced an interim v1 built before the dtype fix
uv run python scripts/build_ml_dataset.py                  # same content_sha256 -> reproducible
uv run pytest && uv run ruff check .                       # 109 passed, clean
```

## How to run / expand

```bash
uv run python scripts/discover_events.py --years 2025              # find events, copy YAML
#   paste the entry into configs/events.yaml, then:
uv run python scripts/ingest.py <new_event_key> --skip-existing    # one request per car, keyless
#   add `<new_event_key>: train|validation|test` to configs/ml_dataset.yaml,
#   bump `version` (v1 -> v2) so the old dataset stays reproducible, then:
uv run python scripts/build_ml_dataset.py
```

Nothing downloads all events automatically. A version whose content changed is refused unless the
version is bumped or `--overwrite` is passed.

## Known limitations

1. **Small pilot:** 4 races, 2 circuits, 1 test race. Any later metric will have high variance and
   will not generalize to Le Mans, Fuji or night running without more events.
2. **Conditional forecast:** the target assumes lap n is green; predicting cautions or pit calls is
   out of scope.
3. **No conditions data:** weather, fuel, tyres and traffic are unavailable. 2024 Imola shows many
   slow green laps (likely changing conditions), which the features cannot explain.
4. **Red flags are not labelled** by the source; around them only quality warnings mark the laps
   (excluded from evaluation, but still in history as non-green laps).
5. **Driver identity** relies on normalized names where the source omits ids (2024 Spa); a driver
   spelling change between events would split one driver into two keys.
6. **No cross-car context** (class pace so far, gap to cars ahead). Possible point-in-time feature
   using `time_of_day_s` alignment; not added (not needed to define the dataset).
7. Per-sample feature computation is O(laps²) per car; ~0.8 s per 6-hour event. Fine for 16 events.
8. Source reliability: 2024 Spa classification `total_time_s` is wrong (357 s for the winner);
   #777 laps duplicated in 2024 events. Neither feeds a feature; both are logged.

## Unresolved blockers

None for Phase 2.1. Lap availability for the 12 non-pilot races is unverified until they are
ingested.
