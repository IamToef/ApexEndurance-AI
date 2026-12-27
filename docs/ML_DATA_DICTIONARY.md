# ML data dictionary — `data/ml/<version>/`

Built by `scripts/build_ml_dataset.py` from published Phase 1 generations. Code:
`src/apex/ml/dataset.py` (samples), `src/apex/ml/build.py` (build, manifest, splits).

## Prediction task

> At the moment car *c* crosses the line to finish lap *n−1*, predict the time of lap *n*,
> **assuming lap n is run as a normal green racing lap**.

- **Prediction timestamp:** end of lap n−1 = `prediction_elapsed_s` (race clock) and
  `prediction_time_of_day_s` (wall clock of the crossing).
- **Target:** `target_lap_time_s` = observed time of lap n, seconds.
- **Conditional forecast.** At the prediction time nobody knows whether lap n will be green, end in
  the pit, or be slowed by a caution. Those outcomes are stored as *retrospective evaluation
  labels* (`eval_eligible`, `target_*`), never as features. A model is evaluated only on
  `eval_eligible` rows; features of every row are legitimate inputs.

## Files

| File | Content |
|---|---|
| `samples.parquet` | one row per prediction opportunity (schema below) |
| `manifest.json` | version, `content_sha256` (hash of the values), config hash, per event the source session `[series, year, session_id]`, input generation and sha256 of each Parquet input, `provenance` (below), row counts by event and split, feature list, validation result |
| `splits.json` | event → split, chronological order, rolling-origin replay folds, final test protocol, rules |

`provenance` in the manifest:
- `source_sha256`: hash of each file that determines the samples (ML code, Phase 1
  `normalize.py`, `config.py`, build script, `pyproject.toml`, `uv.lock`). This is the code identity.
- `git`: `head` (checked-out commit), `source_clean_at_head` (true only if those files are
  committed and unmodified at `head`), `source_changes` (their `git status` lines). A `head`
  with `source_clean_at_head: false` does **not** contain the code that built the dataset.
- `environment`: Python and package versions (pandas, numpy, pyarrow, pyyaml, openwec).
- `raw_manifest_sha256`: hash of each event's `data/raw/<event>/manifest.json` at build time.

Rebuilding an existing version is accepted only after verifying it: all three files exist,
`samples.parquet` has the columns of the current schema with the same names in the same order
(the content hash ignores column names), the samples hash to the recorded `content_sha256`,
`splits.json` matches, and every manifest field except `provenance.git` matches. Otherwise the build stops (bump `version`, or `--overwrite`).
An event key whose source session is already listed under another key is refused.

Versions: `v1` (first pilot build, kept unchanged), `v2` (4 races, used for Phase 2.2; see
[PHASE_2_1_FIX_REPORT.md](PHASE_2_1_FIX_REPORT.md) for the differences from `v1`) and `v3`
(current, Phase 2.3).

`v3` has 38,195 rows from 11 races, with the same columns as `v2`. The 7 added races are all
`train`; the 4 earlier races keep their split, and Spa 2025 is still the only `test` race.
`scripts/check_events.py <event> ...` printed the exclusion checks (thresholds fixed in the
[2.3 spec](specs/2026-12-27-them-chang-dua-do-lai-mo-hinh.md), section 3.3) before any model
was run on them; all 7 passed ([results](benchmark.md)).

The test race can be scored once: the run is refused if `docs/results/` holds any
`*final_test*.json` file. The current code produces the 2.3 numbers; to re-run 2.2 use commit
`03c92be`.

## Sample rules

- One sample per (event, session, car, lap n) for n ≥ 2.
- **Excluded:** lap 1 (no history); target lap with no lap time; lap n whose previous lap n−1 is
  missing from the data (the state before lap n is unknown).
- **Kept but `eval_eligible = false`:** start, in-, out-, caution, after-caution and
  unknown-context target laps; target laps with a Phase 1 quality warning/error on that lap.
- Sorted by `event_key, car_number, lap_number`. `sample_id = event_key|session_id|car|lap`.

## Schema

Time-availability column: **pre** = known at the prediction timestamp; **retro** = only known
after lap n ends (evaluation label, never a feature).

### Identifiers (pre)
| Column | Type | Provenance |
|---|---|---|
| sample_id | str | derived key |
| event_key | str | config |
| year | int | config |
| circuit | str | config event name (e.g. `SPA FRANCORCHAMPS`) |
| session_id | int | observed (OpenWEC) |
| car_number, car_class, vehicle, team | str | observed (classification entry list; entry data is known before the race) |
| lap_number | int | lap n, the lap being predicted |
| replay_seq | Int64 (nullable) | race-wide replay position within the event, by validated wall-clock crossing time (`prediction_time_of_day_s`), ties by car then lap. Null when the clock is missing, goes back for that car, or the cars' first crossings are > 1 h apart (midnight unwrapping ambiguous). An **ordering column, computed over the whole event; never a model input** |

### Features (pre — computed only from laps 1..n−1 of the same car and event)
"Green lap" = Phase 1 `lap_type == "green"` with a lap time: green flag at the line, not
start / in / out / after-caution / unknown-context. Each of those conditions is decided by the
lap itself and the lap before it, so it is known when that lap ends. The Phase 1 whole-race
`is_clean_lap` / 105% filter is **not** used (it looks at future laps).

| Column | Unit | Meaning |
|---|---|---|
| driver_key | str | casefolded name of the lap n−1 driver. Drivers only change in the pit, so for an eligible lap n it is the lap n driver |
| driver_id | float (nullable) | OpenWEC id of that driver; null when the source lists no drivers (WEC 2024 Spa) — use `driver_key` |
| stint_number | count | 1 + observed in-laps up to n−1 |
| lap_in_stint | laps | position of lap n in its pit-to-pit stint (1 = first lap after an in-lap) |
| last_lap_s | s | time of lap n−1 (any type; null if missing) |
| last_lap_type | str | Phase 1 lap type of lap n−1 |
| last_track_status | str | flag at the line on lap n−1: `green`, `fcy`, `other_non_green`, `unknown` |
| green_laps_so_far | count | green laps in history |
| green_last3_median_s, green_last3_mean_s | s | of the last 3 green laps (trailing, not centered) |
| green_last5_median_s, green_last5_mean_s | s | of the last 5 green laps |
| green_car_median_s | s | expanding median of all green laps of the car |
| green_driver_median_s, green_driver_laps | s, count | same, for the current driver's green laps in this race |
| green_stint_median_s, green_stint_best_s, green_stint_laps | s, s, count | green laps in the current stint |
| caution_laps_so_far | count | history laps whose flag at the line was not green |
| laps_since_caution | laps | n − last non-green lap; null if none yet |
| prediction_elapsed_s | s | source race elapsed at the end of lap n−1. It does **not** advance like a wall clock through a suspension (WEC 2024 Spa red flag: +269 s elapsed vs +7 255 s clock), so never order crossings of different cars by it — use `replay_seq` |
| prediction_time_of_day_s | s | clock time of that crossing (+86 400 after midnight) |

Statistics are null when there is no qualifying lap yet. No feature uses other cars, other
events, final results, fastest laps, source stints or OpenWEC race-control periods.

### Targets and evaluation labels (retro)
| Column | Type | Meaning |
|---|---|---|
| target_lap_time_s | float, s | observed time of lap n |
| target_lap_type | str | Phase 1 lap type of lap n |
| target_quality_issue | bool | Phase 1 quality warning/error on lap n (e.g. sector/elapsed inconsistency around a red flag) |
| target_slow_retrospective | bool | Phase 1 `is_slow_unexplained` (> 1.05 × whole-race median). Uses the full race: **evaluation filter only** |
| eval_eligible | bool | `target_lap_type == "green"` and not `target_quality_issue` |
| split | str | `train` / `validation` / `test` from `configs/ml_dataset.yaml` |

## Not available (never fabricated)
Fuel load, tyre compound / age / temperature, telemetry, weather, traffic, stationary pit time,
official race-control messages, penalties. Lap-time trends within a stint therefore mix fuel,
tyres, traffic, track evolution and weather and must **not** be read as tyre degradation.
