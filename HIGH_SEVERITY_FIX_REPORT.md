# High-severity fix report

Date: 2026-11-04. Scope: findings #1–#8 ("Must fix") of [CODE_REVIEW_REPORT.md](CODE_REVIEW_REPORT.md).
Medium/Low findings #9–#15 were not in scope; side effects on them are listed at the end.

## Summary

| # | Finding | Status |
|---|---|---|
| 1 | Cars with no pit entries crash the dashboard | **Resolved** (reproduced, fixed, regression-tested) |
| 2 | No clean laps crash pace calculations / drop participants | **Resolved** |
| 3 | Missing cars escape completeness checks | **Resolved** |
| 4 | Missing out-laps merge stints and compress offsets | **Resolved** for a missing out-lap or any gap after an observed in-lap. A missing *in-lap* is still only flagged, see Remaining issues |
| 5 | Invalid values become clean laps or invented pit entries | **Resolved** for lap records. Results/driver metadata validation was not in scope (#12) |
| 6 | Interrupted processed writes publish mixed generations | **Resolved** |
| 7 | Raw manifest writes can destroy restartability | **Resolved** |
| 8 | Cache identity ignores the resolved session | **Resolved** |

Verification: `uv run pytest` → **79 passed** (was 40). `uv run ruff check .` → **All checks
passed**. The original reproduction probe was re-run against the fixed code and every one of
the 8 failures now behaves correctly. The real Spa 2025 data was re-processed with the fixed
code: same 2,167 laps, same lap-type counts, same pace ranks (#81 143.337 s, 14th; #33
143.480 s, 16th), 157 stints matching the source, and the dashboard runs headlessly with no
exceptions.

## How each issue was reproduced

All findings were reproduced before any change, with a probe script using the synthetic test
fixtures in temporary directories:

| # | Observed before the fix |
|---|---|
| 1 | `pit_loss(pit_stops(4 green laps))` → `AttributeError: 'DataFrame' object has no attribute 'returned_to_track'` |
| 2 | `car_pace(one-lap car)` → `ValueError: index must be a MultiIndex to unstack`; `driver_pace` → `KeyError: 'median_s'`; a 1-lap car next to a normal car was dropped from `car_pace` |
| 3 | `laps_1.json` deleted → build succeeded with only car 2 and **zero** quality issues |
| 4 | Lap 6 (out-lap after in-lap 5) removed → laps 1–10 all in stint 1, lap 7 had `lap_in_stint = 6` |
| 5 | `lap_time_s=True` accepted as a clean 1.0 s lap; `inf` accepted; `crossing_finish_in_pit="false"` → in-lap; a missing flag → silently "no stop" |
| 6 | Simulated failure on `entries.parquet` left new `session.parquet` (event "CHANGED") beside old data |
| 7 | Truncated `manifest.json` → `JSONDecodeError` in `RawStore()`; ingestion could not restart |
| 8 | Session id changed under the same event key → old `session`, `results`, `race_control` files reused |

## Findings

### 1. No pit entries crash the dashboard — Resolved

- **Root cause:** `pit_stops()` built `pd.DataFrame(rows)` from an empty list, which has no
  columns; `charts.pit_loss()` then read `returned_to_track`.
- **Fix:** `pit_stops()` always returns the declared `PIT_COLUMNS` schema with stable dtypes.
  `pit_loss()` plots only rows that have an estimate and draws an explicit empty-state
  figure ("No pit entries with an estimate for the selected cars") otherwise. The same
  empty-state helper is used by `pace_box` and `driver_box`.
- **Files:** `src/apex/analytics/metrics.py`, `src/apex/visualization/charts.py`.
- **Regression tests:** `test_no_pit_entries_keeps_schema_and_chart_renders`,
  `test_retired_after_in_lap_chart_renders`, `test_metrics_on_empty_laps_keep_schema`,
  `test_dashboard_with_no_pit_entries_and_no_clean_laps` (drives the real `app.py` through
  Streamlit `AppTest` with three car selections).

### 2. No clean laps crash pace calculations — Resolved

- **Root cause:** pace stats were computed by grouping *only clean laps* (so groups with no
  clean laps vanished), and `apply(...).unstack()` broke on an empty group result.
  `car_pace` then inner-merged onto that, and `driver_pace` joined totals onto it.
- **Fix:** new `_pace_table()` groups *all* laps of each car/driver and computes stats on
  lap times masked to clean laps. Every participant with lap data keeps a row:
  `clean_laps = 0`, pace null, `class_rank` null (`Int64`). Sorting puts nulls last.
- **Files:** `src/apex/analytics/metrics.py`, `src/apex/visualization/charts.py`.
- **Regression tests:** `test_pace_with_no_clean_laps_anywhere`, `test_all_caution_race`,
  `test_zero_clean_participant_is_kept_beside_normal_ones`, `test_charts_with_no_clean_laps`,
  `test_dashboard_with_no_pit_entries_and_no_clean_laps`.

### 3. Entire missing cars escape completeness checks — Resolved

- **Root cause:** processing looped over files that happened to exist; a missing or empty lap
  file was skipped, and lap-count checks only looked at cars that had laps.
- **Fix:** `build_tables()` derives the *expected* cars from the classification filtered to
  the configured classes. For each one:
  - a missing, damaged (hash mismatch) or other-session lap file → `timing_unavailable`;
  - an empty response → `timing_empty`.

  Each is an `error` when the classification shows laps, and `info` for a zero-lap entry. A
  missing stint file → `source_stints_unavailable` (warning) instead of a crash, and a missing
  race-control file → `race_control_unavailable`. The dashboard shows a red banner naming cars
  without timing, and shows the quality table instead of stopping silently if no car has laps.
- **Files:** `src/apex/processing/normalize.py`, `app.py`.
- **Regression tests:** `test_missing_lap_file_is_an_error_not_a_silent_omission`,
  `test_damaged_lap_file_is_not_used`, `test_empty_lap_response_is_an_error`,
  `test_zero_lap_entry_without_timing_is_only_info`,
  `test_dashboard_reports_cars_without_timing`.

### 4. Missing out-laps merge stints — Resolved (with a documented limit)

- **Root cause:** a new stint was counted only when the *immediately preceding lap number* was
  present and an in-lap, and `lap_in_stint` used `cumcount()` (row position), so any gap
  shifted offsets.
- **Fix:**
  - **Stint boundaries:** a stint now starts after every observed in-lap, whatever follows it
    in the data. `stint_start_lap` is the in-lap number + 1, and `lap_in_stint` is computed from
    lap numbers.
  - **Unknown out-lap:** the unobserved out-lap stays uncertain. The next present lap is not
    labelled an out-lap. It gets the new lap type `unknown_context` (also used after any gap
    or unknown pit flag), which is never a clean lap.
  - **Stints table:** gains `span_laps` and `missing_laps`, and the stint chart uses the
    lap-number span, so bars are no longer compressed.
  - **Pit-entry table:** gains `out_lap_observed`. When the out-lap is missing, the estimate
    is null and `driver_change`/`back_to_back`/`under_caution` are `<NA>` instead of guessed.
    `returned_to_track` now means "any later lap exists", not "lap n+1 exists".
- **Files:** `src/apex/processing/normalize.py`, `src/apex/analytics/metrics.py`,
  `src/apex/visualization/charts.py`.
- **Regression tests:** `test_missing_out_lap_keeps_the_observed_pit_boundary` (replaces the
  old `test_missing_lap_is_reported_and_breaks_no_neighbour_logic`, which asserted that lap 7
  after the gap was `green`), `test_gap_inside_a_stint_does_not_compress_offsets`,
  `test_stint_and_pit_tables_with_missing_out_lap` (asserts stint spans, missing counts, pit
  fields and chart bar spans).

### 5. Invalid values become clean laps or invented pit entries — Resolved for lap records

- **Root cause:** `isinstance(v, (int, float))` accepts `bool` and non-finite floats;
  `bool("false")` is `True`; a missing flag became `False`.
- **Fix:**
  - **Numeric fields:** times and speeds must be finite, positive, non-bool numbers.
    `pit_time_s` must be finite and ≥ 0.
  - **Text and flag fields:** string fields must be strings, and `lap_improvement` must be a
    boolean.
  - **Invalid values:** anything invalid becomes null and is logged (`invalid_time`,
    `invalid_field`).
  - **Pit flag:** `crossing_finish_in_pit` must be a real boolean. Anything else, including a
    missing value, is stored as null (nullable boolean) and logged as `pit_flag_unknown`. An
    unknown flag never creates an in-lap or splits a stint. That lap and the next one are
    `unknown_context`.
- **Files:** `src/apex/processing/normalize.py`.
- **Regression tests:** `test_non_finite_bool_and_string_times_are_rejected` (6 cases),
  `test_invalid_or_missing_pit_flag_is_unknown_not_a_decision` (6 cases),
  `test_invalid_strings_and_pit_time_become_null`.

### 6. Interrupted writes publish mixed generations — Resolved

- **Root cause:** `write_tables()` overwrote the live files one by one.
- **Fix:**
  - **Staging:** `write_tables()` refuses an incomplete table set, writes every table into a
    `.staging-*` directory and reads each back. It then renames the directory to
    `gen-<timestamp>` and finally switches the `CURRENT` pointer file atomically (temp file +
    replace).
  - **Failure:** on any failure the staging directory is deleted and the previous generation
    stays live.
  - **Retention:** the current and one previous generation are kept.
  - **Readers:** `published_dir()` returns the live generation only if all tables exist. The
    dashboard resolves one generation per run and loads every table from it. Its cache is
    keyed by generation path, so a new build is never served stale.
- **Files:** `src/apex/processing/normalize.py`, `app.py`, `scripts/ingest.py`.
- **Regression tests:** `test_failed_publish_keeps_previous_generation` (failure mid-write,
  old generation still live and readable, staging cleaned, pruning),
  `test_failed_first_publish_leaves_nothing_discoverable`,
  `test_incomplete_table_set_is_refused`.

### 7. Raw manifest writes can destroy restartability — Resolved

- **Root cause:** `manifest.json` was overwritten in place. A corrupt manifest crashed
  `RawStore()`, and cached files were trusted on name alone.
- **Fix:**
  - **Atomic manifest:** data and manifest are both written by `_atomic_write()` (temp file +
    replace), so a failed manifest write leaves the previous manifest intact.
  - **Corrupt manifest:** an unreadable manifest is moved to `manifest.json.corrupt-<time>`
    and nothing cached is trusted, so the next run re-fetches instead of failing forever.
  - **Cache check:** a cached file is accepted only if its bytes match the recorded sha256.
    Data replaced without a matching manifest update is re-fetched.
  - **Hashing:** hashes are now computed over the exact bytes written (this also fixes #10).
  - **Older manifests:** hashes written before the fix (text before Windows CRLF translation)
    are still accepted, so existing raw data did not need re-downloading.
- **Files:** `src/apex/ingestion/openwec_source.py`.
- **Regression tests:** `test_truncated_manifest_is_recovered_by_refetching`,
  `test_failed_manifest_write_keeps_previous_records`,
  `test_data_replaced_without_manifest_update_is_refetched`,
  `test_manifest_hash_matches_bytes_on_disk`.

### 8. Cache identity ignores the resolved session — Resolved

- **Root cause:** cache hits were keyed by file name only, and there was no record of which
  session or config the directory belonged to, or whether the last run finished.
- **Fix:**
  - **Cache identity:** a cached file is reused only if its manifest endpoint and params equal
    the request. Every endpoint contains the session id, so files from another session are
    re-fetched.
  - **Directory identity:** `manifest._state` stores the config identity (series, year,
    event, session), the resolved `session_id`, a `complete` flag and the start time of an
    unfinished refresh.
  - **Session change:** ingestion refuses a different session under the same event key unless
    `--refresh` is given.
  - **Interrupted refresh:** an interrupted refresh is resumed by the next run, which
    re-fetches only files older than the refresh start.
  - **Processing:** `build_tables()` refuses to run unless the last ingestion completed and its
    identity matches the current config. Session and results must come from that session, and
    per-car files from another session are treated as unavailable.
  - **CLI:** `scripts/ingest.py` prints these refusals as one clear message.
- **Files:** `src/apex/ingestion/openwec_source.py`, `src/apex/processing/normalize.py`,
  `scripts/ingest.py`.
- **Regression tests:** `test_session_change_under_same_key_is_refused_then_refreshed`,
  `test_stale_file_from_other_session_is_not_reused`,
  `test_processing_refuses_config_that_does_not_match_raw`,
  `test_interrupted_refresh_is_not_accepted_and_resumes`.

## Files modified

| File | Change |
|---|---|
| `src/apex/processing/normalize.py` | stricter validation (#5), classification with `unknown_context`, `pit_status_known`, `stint_start_lap` (#4, #5), expected-car completeness and session-verified loading (#3, #8), generation publishing + `published_dir` (#6) |
| `src/apex/ingestion/openwec_source.py` | `RawDataError`, atomic manifest, corrupt-manifest recovery, byte hashes, endpoint/param/hash cache validation, `_state` identity and resumable refresh (#7, #8) |
| `src/apex/analytics/metrics.py` | stable schemas, `_pace_table` keeping zero-clean participants, stint spans, pit-entry unknowns (#1, #2, #4) |
| `src/apex/visualization/charts.py` | empty-state figures, stint span widths, `unknown_context` marker style (#1, #2, #4) |
| `app.py` | generation-based loading, missing-timing banner, no-lap fallback (#3, #6) |
| `scripts/ingest.py` | clean messages for `RawDataError`, prints the published generation |
| `tests/conftest.py` | fake API with configurable session id and per-car lap responses |
| `tests/unit/test_processing.py`, `tests/unit/test_metrics.py`, `tests/integration/test_pipeline.py` | regression tests above; 3 existing assertions updated (see below) |
| `README.md`, `docs/ARCHITECTURE.md`, `docs/DATA_DICTIONARY.md` | processed layout, manifest state, new lap type, columns and quality checks |

### Existing tests whose expectations changed on purpose

- `test_missing_lap_is_reported_and_breaks_no_neighbour_logic` → replaced. It asserted that a
  lap after a data gap is `green`. That lap's context is unknown, so it is now
  `unknown_context` (finding #4/#5 principle: no assumption for unknown values).
- `test_back_to_back_and_unknown_driver`: a missing driver name now gives
  `driver_change = <NA>` instead of `False`.
- `test_rerun_skips_existing_files`: the manifest now has 8 keys (7 files + `_state`). The
  "no data re-fetch on rerun" check is unchanged and still passes.

## Test results

```
uv run ruff check .   ->  All checks passed!
uv run pytest         ->  79 passed
                          tests/unit/test_processing.py     39
                          tests/unit/test_metrics.py        14
                          tests/integration/test_pipeline.py 26
```

No test needs the network. Real-data checks (manual, not part of the suite):

- **Migration:** `scripts/ingest.py wec_2025_spa_race` on the existing raw directory recorded
  `_state` with **no data re-downloaded**, then published a generation.
- **Output unchanged:** 2,167 laps across 18 cars, quality records unchanged (40 info, 1
  warning), and lap-type counts identical to before. No `unknown_context` laps, because the
  real data has no gaps or invalid flags.
- **Dashboard:** runs headlessly (`AppTest`) with 5 charts and 0 exceptions, including changing
  the car selection.

## Remaining known issues

1. **A missing in-lap can't be detected (#4 limit).** If the in-lap itself is absent from the
   data, the stint boundary isn't observed and two stints are still merged. The out-lap's
   `pit_time_s` marker triggers a `pit_marker_mismatch` warning, but it isn't used to split
   stints because that field is unreliable (whole-minute values).
2. **Validation covers lap records only (#5 limit).** Shape checks for the classification and
   driver lists (empty results, missing `drivers`, duplicate merge keys) belong to #12 and
   were not changed.
3. **One writer per event.** The publish and resume logic assume one writer at a time; two
   concurrent ingestions of the same event are not protected (no lock).
4. **One-time re-ingest needed for existing raw data.** Raw data written before this change has
   no `_state`, so `--offline` refuses it until one normal `ingest.py <event>` run, which needs
   network for session resolution but downloads nothing if files are intact. Already done for
   `wec_2025_spa_race`.
5. **Old files left in place.**
   - `data/processed/wec_2025_spa_race/*.parquet` (8 old flat-layout files) are no longer read
     by anything. I left them in place; they are regenerable and safe to delete.
   - After a session change with `--refresh`, per-car raw files for cars that are no longer in
     the results stay on disk. Processing ignores them because their endpoint is from another
     session.
6. **Behaviour changes for analysts.** Pace metrics now exclude laps after a data gap or an
   unknown pit flag. `stints` has new columns (`span_laps`, `missing_laps`), and `pit_stops`
   has `out_lap_observed` and nullable booleans.
7. **Not verified:** a visual check in a browser, a live API run hitting an error path, and a
   real disk-full condition (simulated in tests by raising `OSError`).

### Side effects on out-of-scope findings (not claimed as resolved)

- **#9 (class narrowing):** processing now reads only cars of the configured classes. A probe
  confirmed that stale LMGT3 files are no longer used after narrowing to HYPERCAR, and the
  missing HYPERCAR timing is reported. No dedicated regression test.
- **#10 (manifest hash bytes):** fixed as part of #7, covered by
  `test_manifest_hash_matches_bytes_on_disk`.
- **#13 (dashboard cache):** table loads are keyed by generation path and the generation list
  is no longer cached. Not separately tested.
- **#11, #12, #14, #15:** unchanged.
