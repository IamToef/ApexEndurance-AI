# Data dictionary

Provenance tags used below:

- **observed** — copied from the OpenWEC API response (Al Kamel timing export), only renamed or typed.
- **derived** — computed by this project from observed fields; the method is given.
- **source-derived** — computed by OpenWEC, not by the timing system. Kept for reference only.

All times are seconds. Car numbers are strings (`"81"`, not `81`).

## Raw layer — `data/raw/<event_key>/`

| File | Endpoint | Notes |
|---|---|---|
| `session.json` | `GET /sessions/{id}` | session id, name, type, `session_at` |
| `results.json` | `GET /sessions/{id}/results` | full classification, all classes, nested `drivers` |
| `race_control.json` | `GET /sessions/{id}/race-control` | source-derived (see below) |
| `laps_<car>.json` | `GET /sessions/{id}/laps/{car}` | every lap of one car |
| `stints_<car>.json` | `GET /sessions/{id}/stints?car=` | source-derived stints |
| `manifest.json` | — | per file: endpoint, params, UTC fetch time, sha256 of the exact bytes on disk, record count, SDK version. `_state`: config identity + resolved `session_id`, whether the last ingestion completed, and the start time of an unfinished refresh |

Raw files are the exact JSON returned, never edited. A cached file is reused only if its manifest
entry has the same endpoint and params and its bytes still match the hash. Processing refuses raw
data whose last ingestion did not complete or was fetched for a different config.

## Processed layer — `data/processed/<event_key>/gen-<timestamp>/*.parquet`

Each build is published as a complete generation directory. The `CURRENT` file names the live
one and is switched atomically after every table is written and read back, so a failed build
leaves the previous generation live. The current and one previous generation are kept.

### session (1 row)
`event_key`, `series`, `year`, `event`, `classes` come from the config. `session_id`,
`session_name`, `session_at` are observed. `session_at` is labelled `+00`, but lap clock
times (`hour_raw`) start at 14:00 for Spa, so the timezone label is unverified.

### entries (one row per car, all classes)
| Column | Type | Provenance |
|---|---|---|
| car_number, car_class, team, vehicle, tyre_supplier | str | observed |
| is_focus | bool | derived: every `focus` rule in the config is a case-insensitive substring of that field |

### drivers (one row per car × driver)
| Column | Type | Provenance |
|---|---|---|
| car_number, driver_id, slot, first_name, last_name, country | | observed (`country` often null) |
| full_name | str | derived: `first_name + " " + last_name` |

### results (one row per car)
`position`, `status`, `laps_completed`, `total_time_s`, `gap_to_first_s`, `fl_lap_number`,
`fl_time_s`, `fl_kph` — all observed. `position` is overall, not class position.
`gap_to_first_s` is null for the overall leader **and for every car a lap or more down**
(23 of 36 at Spa, including all LMGT3 cars) — the source gives no gap in laps.

### laps (one row per car × lap; configured classes only)

| Column | Type | Provenance / meaning |
|---|---|---|
| car_number, lap_number | str, int | observed; unique together (duplicates are removed and logged) |
| driver_name | str | observed. Casing differs from `drivers` (e.g. `Charlie EASTWOOD`) |
| driver_id | int | derived: case- and whitespace-insensitive match of `driver_name` to the car's `drivers.full_name`; null if unmatched (logged) |
| lap_time_s, s1_s, s2_s, s3_s | float | observed. Non-positive values set to null and logged. At Spa 2025, s1+s2+s3 equals lap_time_s exactly on every lap |
| kph, top_speed_kph | float | observed |
| lap_improvement | bool | observed (personal-best flag from timing) |
| crossing_finish_in_pit | bool, nullable | observed: the lap ended in the pit lane. Null when the source value is missing or not a boolean (pit status unknown) |
| flag_at_fl | str | observed: `GF`, `FCY`, `Other`. `Other` covers safety car **and** the chequered lap |
| pit_time_s | float | observed but **unreliable**: whole numbers only (0, 1, 2, 11 at Spa) — looks like truncated minutes. Used only as a presence marker for the cross-check |
| elapsed_raw, hour_raw | str | observed, unparsed (`m:ss.sss` or `h:mm:ss.sss`; clock `hh:mm:ss.sss`) |
| race_elapsed_s | float | derived: parsed `elapsed_raw` |
| time_of_day_s | float | derived: parsed `hour_raw`, +86 400 after a midnight crossing |
| track_status | str | derived from `flag_at_fl`: `green`, `fcy`, `other_non_green`, `unknown` |
| pit_status_known | bool | `crossing_finish_in_pit` was a real boolean |
| is_in_lap | bool | `crossing_finish_in_pit` is True (observed); unknown status is never an in-lap |
| is_out_lap | bool | derived: the previous lap (n−1, present) was an in-lap |
| is_start_lap | bool | lap 1 |
| is_after_caution | bool | derived: previous lap's flag was not green (the restart lap starts under caution even if it ends green) |
| lap_type | str | derived, first match wins: `in_lap`, `unknown_context`, `out_lap`, `start`, `caution_or_other`, `after_caution`, `green`. `unknown_context` = own pit status unknown, or previous lap missing or with unknown pit status |
| is_racing_lap | bool | `lap_type == "green"` and a lap time exists |
| is_slow_unexplained | bool | derived **assumption**: racing lap > 1.05 × the car's median racing lap. Cause (traffic, off, slow zone) not observed |
| is_clean_lap | bool | racing lap and not slow-unexplained. **Every pace metric uses only these** |
| stint_number, stint_start_lap, lap_in_stint | int | derived: a stint starts on the lap after each observed in-lap, even when that lap is missing from the data. `lap_in_stint` = lap_number − stint_start_lap + 1, so gaps don't compress it. Matches OpenWEC's own stint count for all 18 cars at Spa |

### race_control
`flag`, `label`, `start_lap`, `end_lap`, `duration_laps`. **Source-derived**: OpenWEC takes the
most common `flag_at_fl` per lap number across all cars. Lap numbers follow the overall
leader, so they don't line up with GT3 lap numbers. Not used for lap classification.

### source_stints
OpenWEC's stint table. `tyre_age_laps`, `degradation_s_per_lap` and `baseline_pace_s` are
OpenWEC's own calculations from timing alone; the names suggest tyre data that does not exist
in the source. Kept only to cross-check our stint split.

### quality (one row per finding)
| Column | Meaning |
|---|---|
| car_number, lap_number | scope (null = whole car / whole event) |
| check | see below |
| severity | `error` (data unusable / requirement failed), `warning` (needs a look), `info` (expected, explained) |
| detail | human-readable |

Checks: `malformed_record`, `invalid_time`, `duplicate_lap` (`info` when the copies are equal
after normalizing driver-name case/spacing, `warning` for any other difference), `missing_laps`, `null_<field>`,
`sector_sum_mismatch`, `unparsed_elapsed`, `elapsed_inconsistent` (elapsed step ≠ lap time by
>0.05 s), `elapsed_not_monotonic`, `time_of_day_not_monotonic`, `pit_marker_mismatch`,
`slow_unexplained`, `driver_unmatched`, `lap_count_mismatch` (vs classification),
`stint_count_mismatch` (vs OpenWEC stints), `pit_time_unreliable`, `no_focus_cars`,
`invalid_field` (non-string text, non-boolean flag set to null), `pit_flag_unknown`,
`timing_unavailable` / `timing_empty` (a car of a configured class has no valid lap file / an
empty one: `error` if the classification shows laps, `info` for a zero-lap entry),
`source_stints_unavailable`, `race_control_unavailable`, `drivers_unavailable` (the
classification lists no drivers, so lap drivers have no id).

## Analytics outputs (computed on demand, `apex.analytics.metrics`)

| Function | Rows | Key columns |
|---|---|---|
| `car_pace` | car with lap data (cars with 0 clean laps kept, rank null) | clean_laps, best_s, median_s, mean_s, std_s, iqr_s, cv_pct, class_rank (by median), gap_to_class_best_median_s |
| `driver_pace` | car × driver (0-clean drivers kept) | same pace stats + total_laps |
| `stints` | car × stint | start/end lap, span_laps (from lap numbers), laps (present in data), missing_laps, clean_laps, caution_laps, drivers, ended_with_pit_entry, median_clean_s, `pace_trend_s_per_lap_uncontrolled` |
| `pit_stops` | in-lap | driver_in/out, driver_change, in/out lap times, out_lap_observed, under_caution, back_to_back, returned_to_track, `pit_loss_est_s`. If the out-lap is missing: out-lap fields and the estimate are null, and driver_change / back_to_back / under_caution are `<NA>` (unknown) unless the in-lap decides them. Always returns these columns, even with no rows |
| `lap_type_summary` | car | lap counts by type, clean, total |

- `pace_trend_s_per_lap_uncontrolled`: slope of a straight-line fit of clean-lap time against
  lap-in-stint (≥5 clean laps). Mixes fuel burn, tyre wear, traffic and track evolution. **Not a
  tyre-degradation measurement.**
- `pit_loss_est_s`: in-lap + out-lap − 2 × the car's median clean lap. Includes pit-lane
  travel, stationary time and in/out-lap driving. Not comparable when `under_caution` or
  `back_to_back`. Penalties (drive-through, stop-and-go) can't be told apart from service stops.
