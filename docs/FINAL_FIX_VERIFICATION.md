# Final fix verification — findings #2 and #5

Date: 2026-11-04. Stage 1 result: **PASS**. Both findings are **VERIFIED_FIXED** for the failures identified in the prior review. Stage 2 was started only after this gate passed.

## Scope and method

Read `CODE_REVIEW_REPORT.md`, `docs/HIGH_SEVERITY_VERIFICATION_REPORT.md`, and `docs/REMAINING_FIX_REPORT.md`. Inspected the actual normalization, analytics, chart and dashboard code and the regression tests. Used independent in-memory probes and temporary mocked ingestion/publication, in addition to the project's tests. The fix report's claims were not used as proof.

No application source, tests, configuration, dependencies or existing datasets were changed. No fixes or Phase 2 work were implemented. Temporary probe data and normal ignored test caches are separate from the saved race dataset.

Before/after aggregate SHA-256 checks matched for all **19 inspected source/test/config/dependency files** and **65 existing dataset files**, including raw JSON, processed generations and `CURRENT`.

| Check | Status | Evidence |
|---|---|---|
| Complete Pytest suite | PASS | `uv run pytest -q`: **92 passed in 16.00 s**, exit 0. |
| Complete Ruff checks | PASS | `uv run ruff check .`: **All checks passed!**, exit 0. |
| #2 nullable/no-clean timing analytics | PASS — VERIFIED_FIXED | Original failures and additional null representations reproduced without crashes or fabricated timing statistics. |
| #5 unknown pit-status propagation | PASS — VERIFIED_FIXED | Unknown subsequent pit flags remain nullable in tables and receive an uncertainty label in the chart. |
| Newly introduced High-severity regressions in affected paths | PASS | None found by source inspection, the complete suite and independent edge-case probes. This is bounded verification, not proof for every possible input. |

## Finding #2 — VERIFIED_FIXED

**Code evidence:** `src/apex/processing/normalize.py:115-116` casts validated numeric fields to float, including all-null columns. `src/apex/analytics/metrics.py:26-29` converts stored lap times to numeric floats; `_pace_table()` uses it at `:43`, `stints()` at `:80`, and `pit_stops()` at `:114`. Conversion now happens before quantiles, medians, polynomial fits or pit-loss arithmetic.

**Independent reproductions: PASS.** Constructed eight-lap datasets with an observed pit entry and all lap/sector times separately set to `None`, `True`, `False`, positive infinity, negative infinity, NaN and the string `"100"`. Validation made these null, and car pace, driver pace, pit entries and stints returned unavailable statistics as null. The car retained zero clean laps, eight total laps and a null class rank. No `None + None` or object-quantile exception remained.

Each case was also passed to analytics with an explicitly object-typed all-`None` timing column and with a pandas nullable `Float64` all-`pd.NA` column. Both representations were handled correctly. A separate mocked ingest → normalization → generation publication → actual Streamlit `AppTest` run with two all-null-time cars passed, including individual car selections and unzoomed laps.

**Regression-test assessment:** The new coverage directly addresses the previously missed cases:

- `tests/unit/test_metrics.py:150`: four null/invalid timing variants, pace/rank/pit/stint null results.
- `tests/unit/test_metrics.py:164`: object-typed null timing from storage.
- `tests/unit/test_metrics.py:172`: null-time car alongside a normal car, preserving the normal car's rank and pace.
- `tests/unit/test_metrics.py:181`: chart functions with null timing.
- `tests/integration/test_pipeline.py:340`: the original dashboard crash path with all-null lap times.

All passed. Existing one-lap, all-caution, empty-input and mixed-participant tests also passed. The independent probes extend the committed parametrization with `False`, negative infinity, NaN, nullable storage and null sector columns.

**Remaining limitation, not a failed fix:** `src/apex/visualization/charts.py:43-44` still constructs the zoom lower bound from the minimum lap time. For an all-null car it is undefined; headless execution passes, but its browser appearance is **NOT_VERIFIED**. No usable time or rank is invented by the analytics.

## Finding #5 — VERIFIED_FIXED

**Code evidence:** `src/apex/analytics/metrics.py:32-36` centralizes observed/unknown/false pit-entry status. `pit_stops()` uses it for the subsequent lap at `:129`; `stints()` uses it for the last lap at `:93`. These output fields retain nullable boolean types. `src/apex/visualization/charts.py:118-120` explicitly labels an unknown subsequent pit status as `out-lap pit status unknown` instead of silently calling it green.

**Independent reproductions: PASS.** With eight 100-second laps, observed entry on lap 3 and a null pit flag on lap 4:

- Exactly one observed pit entry remained; no second entry was invented.
- `back_to_back` was null with pandas `boolean` dtype, rather than false.
- The chart trace included `out-lap pit status unknown` and did not label that point green.
- A separate stint ending on an unknown pit flag returned null `ended_with_pit_entry`.

The numeric loss estimate may remain available because the two lap times are observed. Its uncertain overlap with a possible additional entry is now explicit; this is the option permitted by the previous review, not evidence of measured stationary service time.

**Regression-test assessment:**

- `tests/unit/test_metrics.py:199`: unknown subsequent pit status and no invented entry.
- `tests/unit/test_metrics.py:206`: known back-to-back and ordinary statuses stay definite.
- `tests/unit/test_metrics.py:211`: uncertain final stint status, with unchanged normal behavior.
- `tests/unit/test_metrics.py:219`: asserts the chart's uncertainty label and absence of green labeling for that point.
- `tests/integration/test_pipeline.py:350`: dashboard smoke path for an unknown flag after an entry.

All passed. The integration test guards execution, while the unit tests assert the formerly wrong values and labels. Existing validation tests still exclude malformed flags/times from observed entries and clean laps.

## Regression assessment and gate decision

The changes reach normalization, all four affected analytics paths, chart labeling, and regression tests. The complete suite retains coverage of no-stop handling, missing timing, gap-aware stints, failed publication, manifest recovery and interrupted refreshes. No new High-severity regression was found in the changed paths.

**Gate decision: PASS — proceed to Phase 1 UAT.** The UAT results and final signoff recommendation are in `docs/PHASE_1_UAT_REPORT.md`.

Not verified here: physical power-loss/disk-full behavior, live API failures, every possible malformed input, browser appearance of null-time charts, or official FIA/ACO timing accuracy. These do not reinstate the two reproduced code defects.
