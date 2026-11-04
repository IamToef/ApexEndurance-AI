# Remaining fix report: findings #2 and #5

Date: 2026-11-04. Scope: the two PARTIALLY_FIXED items in
[HIGH_SEVERITY_VERIFICATION_REPORT.md](HIGH_SEVERITY_VERIFICATION_REPORT.md). Nothing else changed.

| Finding | Status |
|---|---|
| #2 Nullable lap-time analytics (High) | **Resolved**: reproduced, fixed, regression-tested end to end |
| #5 Unknown pit status propagation (Medium) | **Resolved**: reproduced, fixed, regression-tested |

## Reproduction (before the fix)

The verification report's minimal snippet, run unchanged:

- **All `lap_time_s = None` (nonempty):** the column had `object` dtype. `car_pace()` and
  `driver_pace()` raised `TypeError: dtype 'object' does not support operation 'quantile'`, and
  `pit_stops()` raised `TypeError: unsupported operand type(s) for +: 'NoneType' and 'NoneType'`.
- **Observed in-lap 3, unknown pit flag on lap 4:** `pit_stops()` gave
  `back_to_back=False`, and the chart showed the point as "green".

## Changes

### #2: lap times are numeric before any calculation

- **`src/apex/processing/normalize.py`**, `validate_laps()`: this is the root cause. The
  numeric lap fields (lap/sector times, speeds, `pit_time_s`) are now cast to `float` after
  validation. A column with only nulls is therefore `float64` (NaN), not `object`. The real
  data's dtypes don't change.
- **`src/apex/analytics/metrics.py`**: a new `_lap_times()` helper converts `lap_time_s` to
  float before statistics or arithmetic, in case a table is read back from storage with an
  `object` or null-typed column. `_pace_table()` (behind `car_pace` and `driver_pace`),
  `stints()` and `pit_stops()` use it. When there are no usable times, the pace stats, ranks,
  in/out-lap times and `pit_loss_est_s` are null. No numbers are substituted.

### #5: unknown pit status stays unknown

- **`src/apex/analytics/metrics.py`**: a new `_pit_entry_status(lap)` returns `True` for an
  observed in-lap, `<NA>` when that lap's `pit_status_known` is false, and `False` otherwise.
  - `pit_stops().back_to_back` uses it for the out-lap, so it is `<NA>` (nullable `boolean`)
    when the out-lap's pit status is unknown.
  - `stints().ended_with_pit_entry` used the same `bool(...)` conversion. It now uses the same
    helper and is nullable `boolean`.
  - The unknown lap is still never counted as a pit entry.
- **`src/apex/visualization/charts.py`**, `pit_loss()`: entries with `back_to_back = <NA>`
  are plotted under their own label, "out-lap pit status unknown", instead of "green". The
  estimate stays in the table (it is computed only from observed lap times), and the label
  warns that a second pit entry may be hidden in it.

No other modules were modified.

## Regression tests added (13)

`tests/unit/test_metrics.py`:

| Test | Covers |
|---|---|
| `test_all_null_or_invalid_lap_times_give_null_metrics` ×4 (`None`, `True`, `inf`, `"100"`) | #2: car/driver pace, pit entries and stints return null metrics, no crash |
| `test_object_typed_null_times_from_storage_are_handled` | #2: object-typed column passed straight to analytics |
| `test_null_times_mixed_with_normal_car` | #2 edge case: a null-time car next to a normal car; the normal car's pace and rank are unaffected |
| `test_charts_with_all_null_lap_times` | #2: lap chart (zoomed and not), pace, driver and pit charts |
| `test_unknown_out_lap_pit_status_is_not_back_to_back_false` | #5: `back_to_back` is `<NA>` with nullable dtype; no invented entry |
| `test_known_out_lap_pit_status_stays_definite` | #5 normal case: a known status still gives `True`/`False` |
| `test_stint_ending_on_unknown_pit_status_is_unknown` | #5: `ended_with_pit_entry` is `<NA>`; normal case unchanged |
| `test_pit_chart_labels_unknown_out_lap_status` | #5: chart labels the point as uncertain, not "green" |

`tests/integration/test_pipeline.py` (mocked ingest → build → generation publish → Streamlit
`AppTest`, three car selections, zoomed and unzoomed lap chart):

| Test | Covers |
|---|---|
| `test_dashboard_with_all_null_lap_times` | #2 end to end (failed at `app.py:81` per the verification report) |
| `test_dashboard_with_unknown_pit_flag_after_entry` | #5 path through the dashboard (no-crash check) |

**Do the new tests catch the defects?** I ran them against a scratch copy with the three
code fixes reverted. **9 failed**: all four null/invalid cases, the object-typed case, the
chart case, the dashboard null case, and both `back_to_back` table and chart assertions.
These new tests passed on the reverted copy:

- the two normal/edge-case tests, as intended;
- the stint test, because its change was not part of the revert;
- the unknown-flag dashboard test, which only guards against crashes. The original #5 defect
  was a wrong value, not a crash, and the unit tests catch it.

## Test results

```
uv run ruff check .   ->  All checks passed!
uv run pytest         ->  92 passed   (79 before; +13)
                          tests/unit/test_processing.py      39
                          tests/unit/test_metrics.py         25
                          tests/integration/test_pipeline.py 28
```

Real Spa 2025 data, rebuilt with `--offline`:

- Output unchanged: 2,167 laps, same quality records, #81 143.337 s (rank 14), #33 143.480 s
  (rank 16), 157 stints.
- `back_to_back`: 8 True, 131 False, 0 unknown. That is expected, since the real data has no
  invalid pit flags.
- Dashboard: runs headlessly with 5 charts and no exceptions.

## Unresolved / not covered

- An entry whose out-lap pit status is unknown keeps its numeric `pit_loss_est_s` in the
  table. It is only labelled in the chart, not suppressed. Analysts reading the table must
  check `back_to_back` themselves.
- The lap chart's zoom range is computed from the car's fastest lap. With all times null it
  gets an undefined lower bound. It renders without error in `AppTest`, but I didn't check it
  visually in a browser.
- Other residual points in the verification report (malformed-only lap responses under #3,
  extra permanent tests suggested for #6–#8) were out of scope and are unchanged.
- Phase 2 was not started.
