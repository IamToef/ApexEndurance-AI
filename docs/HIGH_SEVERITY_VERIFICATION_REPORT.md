# Independent verification of High-severity fixes #1–#8

Date: 2026-11-04. Scope: the eight High findings in `CODE_REVIEW_REPORT.md` and the claims in `HIGH_SEVERITY_FIX_REPORT.md`.

What this change does: The fixes add stable analytics schemas, explicit missing-timing reporting, stricter lap validation, gap-aware stint boundaries, atomic generation publication, and raw-cache identity/recovery checks. This review inspected the implementation and callers and ran independent reproductions rather than accepting the fix report as evidence.

## Status summary

| Finding | Status | Result |
|---|---|---|
| #1 No pit entries crash dashboard | VERIFIED_FIXED | Empty stop tables and empty-state charts work. |
| #2 No clean laps crash pace calculations / omit participants | PARTIALLY_FIXED | Numeric no-clean cases work; all-null lap times still crash both pace functions and the dashboard. |
| #3 Missing cars escape completeness checks | VERIFIED_FIXED | Missing/empty/damaged files are reported; the dashboard identifies missing cars. |
| #4 Missing out-laps merge stints and compress offsets | VERIFIED_FIXED | Observed pit boundaries survive gaps; lap offsets and timeline spans are correct. |
| #5 Invalid values become clean laps or invented pit entries | PARTIALLY_FIXED | Validation/classification are corrected, but pit analytics turn an unknown subsequent pit flag into `back_to_back=False`. |
| #6 Interrupted processed writes publish mixed generations | VERIFIED_FIXED | Staged publication preserves the previous generation under injected table-write and pointer-replacement failures. |
| #7 Raw manifest writes destroy restartability | VERIFIED_FIXED | Corrupt manifests recover; failed writes preserve the previous manifest and changed data is refetched. |
| #8 Cache ignores resolved session | VERIFIED_FIXED | Session changes are refused unless refreshed; interrupted refreshes block processing and resume correctly. |

**Verdict: six verified fixes, two partial fixes. Do not close all eight findings yet.** No unrelated Medium/Low review or Phase 2 work was performed.

## Checks performed

- Read both reports, changed application modules, CLI, all three test modules and fixtures; traced their callers through `app.py` and charts. Used the Ponytail review workflow. No repository `AGENTS.md` was found.
- Complete `uv run pytest -q`: **79 passed in 8.69 seconds**, exit code 0.
- Complete `uv run ruff check .`: **All checks passed!**, exit code 0.
- Independent probes ran through `uv run python -` with fixture data, `unittest.mock.patch`, temporary directories, and assertions. No probe was saved as a source or test file. All synthetic ingestion was mocked; no live ingestion ran.
- Independently rebuilt existing Spa data **in memory**: 2,167 laps, 18 cars, 157 stints; #81 median 143.337 seconds, pace rank 14; #33 median 143.480 seconds, pace rank 16. The current real-data Streamlit `AppTest` reported zero exceptions.
- Failure probes intentionally produced exceptions where documented below. Their successful execution does not mean the application handled those scenarios correctly.
- The application files are untracked in the current checkout. This verifies current filesystem behavior against the original scenarios, not a commit diff or authorship. No source, tests, or existing datasets were intentionally modified; the deliverable is this report. Normal ignored test/cache files may be produced by the checks.

## #1 — VERIFIED_FIXED

**Implementation evidence:** `src/apex/analytics/metrics.py:21-23` declares the stop schema; `:121-125` preserves columns and usable boolean/numeric types for an empty result. `src/apex/visualization/charts.py:108-115` returns an empty-state figure when no estimates exist. The dashboard uses these functions at `app.py:101-104`.

**Independent reproduction:** Classified four green laps with no stop. `pit_stops()` returned zero rows with the expected columns; `pit_loss()` returned an annotated figure without raising. The full suite also covers a retirement on the last in-lap and the actual dashboard with no pit entries.

**Regression-test assessment:** Adequate for the original defect: `tests/unit/test_metrics.py:62` (`test_no_pit_entries_keeps_schema_and_chart_renders`), `:70` (retired after in-lap), `:132` (empty lap input), and `tests/integration/test_pipeline.py:152` (dashboard car selections) all passed. Null-time arithmetic with an actual stop is a separate residual edge case described under #2.

## #2 — PARTIALLY_FIXED

**Implementation evidence:** `src/apex/analytics/metrics.py:26-42` groups all participants and masks non-clean times. `:45-57` retains zero-clean participants with lap data and uses nullable class ranks. Charts handle empty clean distributions at `src/apex/visualization/charts.py:58-79`.

**Original reproductions:** A one-lap car beside a normal car remains in both pace tables with `clean_laps=0`, null median/rank and its total lap count. All-caution and numeric one-lap-only datasets no longer raise. These checks passed independently and in the suite.

**Remaining High issue: all-null lap times still crash the dashboard.** A nonempty dataset whose `lap_time_s` values are all `None` retains an object-typed column. `_pace_table()` calls group quantiles on it at `src/apex/analytics/metrics.py:38` and raises `TypeError: dtype 'object' does not support operation 'quantile'`. Both `car_pace()` and `driver_pace()` fail. A full mocked ingest → build → generation publish → `AppTest` reproduction with four laps for each of two cars, all lap times null, failed at **`app.py:81`** with that exact exception. Null timing fields are supported by validation, so this is a supported data shape, not a misuse of the analytics API.

**Related residual error in the affected path:** With an observed pit entry and all times null, `pit_stops()` reaches `src/apex/analytics/metrics.py:119` and raises `TypeError: unsupported operand type(s) for +: 'NoneType' and 'NoneType'`. Converting output columns to float at `:124-125` happens after the failing arithmetic. This was reproduced directly; it is not claimed as a newly introduced regression because the old implementation also performed unchecked arithmetic.

**Recommended follow-up:** Establish numeric nullable/float types before statistics and pit arithmetic, and return null estimates for unavailable times. Add all-null and all-invalid-times-after-validation tests through both analytics and the dashboard.

**Regression-test assessment:** `tests/unit/test_metrics.py:85`, `:94`, `:100`, `:109`, `:132` and `tests/integration/test_pipeline.py:152` passed and cover the original numeric no-clean cases well. They use numeric lap times or entirely empty frames; they do not cover a nonempty all-null timing column. Passing these tests therefore does not establish a complete fix.

## #3 — VERIFIED_FIXED

**Implementation evidence:** `src/apex/processing/normalize.py:267-290` enumerates expected cars in configured classes, reports missing/invalid files or empty responses, and distinguishes zero-lap entries. `src/apex/ingestion/openwec_source.py:126-145` verifies file hashes and session association. `app.py:43-54` shows missing-car errors and an explicit fallback when no cars have timing.

**Independent reproduction:** Deleted the focus car's lap file from a complete temporary ingestion. Processing reported `('1', 'timing_unavailable', 'error')` and retained car 2. Deleting both lap files and publishing the resulting quality tables produced a dashboard with no exceptions, a red error naming **#2 and #1**, and `No car in this event has usable lap data.`

**Regression-test assessment:** Adequate for the original missing/empty file issue. `tests/integration/test_pipeline.py:108` tests missing lap and stint files, `:118` damaged data, `:124` empty responses, `:130` zero-lap entries, and `:141` the missing-car banner; all passed. The independent all-missing dashboard probe supplements a case absent from the committed tests.

**Boundary not established by these tests:** If a nonempty response contains only rejected records, processing logs `malformed_record` but does not add a post-validation `timing_unavailable`/`timing_empty` record. An independent probe confirmed this, so the missing-timing banner is not guaranteed for that distinct malformed-response case. The original missing/empty file scenarios are fixed; a post-validation completeness assertion would strengthen this boundary.

## #4 — VERIFIED_FIXED

**Implementation evidence:** `src/apex/processing/normalize.py:145-175` separates observed out-laps from unknown context, advances stints after an observed in-lap even across a gap, and derives offsets from lap numbers. `src/apex/analytics/metrics.py:60-83` reports spans and missing counts. `src/apex/visualization/charts.py:86-105` uses `span_laps` for bar width. `src/apex/analytics/metrics.py:100-119` leaves missing-out-lap estimates and undecidable fields null.

**Independent reproduction:** Removed lap 6 after the fixture's in-lap 5. Lap 7 now belongs to stint 2, whose expected start is lap 6, and has `lap_in_stint=2`. Stints report missing counts `[0, 1]`; lap 7 is unknown context rather than a guessed out-lap or clean lap. The source pit boundary is no longer lost.

**Regression-test assessment:** Strong coverage of the original defect: `tests/unit/test_processing.py:99` checks boundary, offset and lap classification; `:112` checks a gap inside a stint. `tests/unit/test_metrics.py:118` checks start/end/span/count/missing values, uncertain pit fields, and actual chart bar spans. All passed.

The documented missing-*in*-lap limitation does not invalidate this fix: an unobserved stop is a different case from the original observed pit boundary followed by a missing out-lap. It was not treated as a requirement to invent a stop.

## #5 — PARTIALLY_FIXED

**Implementation evidence:** `src/apex/processing/normalize.py:63-65`, `:88-114` reject booleans/non-finite numbers and malformed strings, preserve pit flags as nullable booleans, and log validation issues. `:144-168` prevents unknown-context laps from becoming clean laps or invented observed pit entries.

**Original reproductions:** Independently tested `True`, `False`, positive/negative infinity, NaN and a numeric string as lap times; each became null and was excluded from clean laps. String/integer/null pit flags did not create entries. These scenarios now pass.

**Remaining integration defect, Medium severity: unknown pit status becomes a definite decision downstream.** `classify_laps()` correctly represents unknown status with `pit_status_known=False` and an internal observed-entry flag of false. But `pit_stops()` ignores `pit_status_known` and uses **`back = bool(nxt['is_in_lap'])` at `src/apex/analytics/metrics.py:110`**, publishing `back_to_back=False` when the next lap's pit status is actually unknown.

**Independent reproduction:** Built eight 100-second laps, with an observed in-lap at lap 3 and `crossing_finish_in_pit=None` on lap 4. Classification excluded unknown-context laps correctly, but the pit table reported `back_to_back=False`, `pit_loss_est_s=0.0`. The plot at `src/apex/visualization/charts.py:116-121` displayed the point as `green, same driver`, without indicating that a consecutive pit entry was unobserved rather than ruled out. This does not invent a new stop, but it violates the fix's intended distinction between false and unknown.

**Recommended follow-up:** Propagate unknown pit status into a nullable `back_to_back` result, and retain that uncertainty in the chart label or suppress estimates whose overlap cannot be established. Add an unknown pit flag specifically on the lap after an observed entry, asserting table and chart behavior.

**Regression-test assessment:** `tests/unit/test_processing.py:119` (six numeric cases), `:131` (six unknown-flag cases), and `:147` (other invalid fields) all passed. They adequately test validation and classification but never send an unknown pit flag through pit analytics after an observed stop. The existing nullable-driver test at `tests/unit/test_metrics.py:46` covers missing driver identity, not this pit-status uncertainty.

## #6 — VERIFIED_FIXED

**Implementation evidence:** `src/apex/processing/normalize.py:350-381` rejects incomplete table sets, writes and reads back a staged generation, and atomically replaces `CURRENT` only afterward. `:384-393` resolves only published complete generations. `app.py:15-31`, `:39-41` resolves one generation and uses that same path for all table reads; cache keys include it. `scripts/ingest.py:48` uses the new writer.

**Independent reproduction:** Published a valid temporary generation, then injected an `OSError` when writing `entries.parquet`. The previously published directory remained current. Separately injected failure at `CURRENT.tmp.replace(CURRENT)`, after generation files existed; the previous generation still remained current. The suite additionally confirms failed first publication is undiscoverable, incomplete sets are refused, staging is cleaned, and retention prunes old generations.

**Regression-test assessment:** `tests/integration/test_pipeline.py:171`, `:203`, `:219` all passed. Appropriate coverage of the original mixed-generation write failure. Pointer-replacement failure was independently checked but is not retained as a test. A readback failure and dashboard rerun after generation replacement would be useful permanent cases.

**Limit:** Verification assumes the documented single writer. Retaining only one prior generation does not pin indefinitely slow readers; a reader holding a generation across two successful publications may lose that directory. No claim of multi-writer safety, reader pinning, power-loss durability, or filesystem `fsync` guarantees is made.

## #7 — VERIFIED_FIXED

**Implementation evidence:** `src/apex/ingestion/openwec_source.py:79-82` writes bytes to a temporary file and replaces the target; `:99-116` quarantines invalid manifests and uses atomic manifest writes. `:126-136` checks hashes, including legacy newline-normalized hashes; `:147-158` hashes the exact new data bytes. Cache validation detects replacement data that did not receive matching manifest metadata.

**Independent reproductions:**

1. Truncated a temporary manifest to invalid JSON, reran ingestion, and verified lap data was refetched and the build succeeded.
2. Changed results bytes through `RawStore.save()` but injected failure at the subsequent manifest commit. The previous manifest remained byte-for-byte unchanged; a fresh ingestion refetched results and recovered.
3. Injected a partial write to `manifest.json.tmp` itself, then raised `OSError`. The live manifest remained unchanged; the next ingestion succeeded.

**Regression-test assessment:** `tests/integration/test_pipeline.py:229`, `:239`, `:258`, `:266` all passed. They cover corrupt-manifest recovery, preserved manifest records, data/metadata mismatch refetch, and actual byte hashes. The test at `:239` fails the first manifest write during ingestion, so it fails before any refresh data replacement; the independent post-data and partial-temporary-write probes above provide stronger evidence than that test alone. Preserve those cases as regression tests in future work.

Recovery may require API access because corrupt metadata is discarded rather than inferred from raw files. That behavior is explicit and preferable to trusting unverified cached data. Physical power-loss durability was not tested.

## #8 — VERIFIED_FIXED

**Implementation evidence:** `src/apex/ingestion/openwec_source.py:126-145` checks endpoint/params/hash on ingestion and session association on processing. `:168-178` requires a complete ingestion and matching config identity. `:189-208` refuses session/config changes without refresh, records incomplete refresh state and resumes files older than its start. `src/apex/processing/normalize.py:233-245` invokes these checks before using required metadata.

**Independent reproductions:** Changed the fake resolver's session ID from 772 to 999 under the same event key: plain ingestion was refused, explicit refresh succeeded, and processed metadata reported 999. Interrupted a refresh and verified processing refused it; a plain rerun completed it. Also interrupted a refresh **after car 2 had been refreshed but before car 1**: resumption fetched only car 1's laps/stints plus discovery, reusing the files already refreshed.

**Regression-test assessment:** `tests/integration/test_pipeline.py:277`, `:289`, `:299`, `:305` all passed. They cover changed sessions, stale endpoint metadata, offline config mismatch, and an interrupted refresh. The committed interruption test fails before either car refreshes; the independent after-first-car probe verifies the additional mixed-age case. A direct parameter-mismatch assertion and permanent after-first-car interruption test would improve coverage without changing the fix's verified status.

## Minimal reproduction of the remaining gaps

Run from the repository root; this only constructs in-memory data:

```python
import sys
import pandas as pd
sys.path.insert(0, 'tests')
from conftest import make_laps
from apex.processing.normalize import validate_laps, classify_laps
from apex.analytics import metrics

def normalized(rows):
    issues = []
    return classify_laps(validate_laps(rows, issues), issues)

rows = make_laps('1', [100] * 4, pit_in={2})
for row in rows:
    row['lap_time_s'] = None
laps = normalized(rows)
entries = pd.DataFrame([{'car_number': '1', 'car_class': 'LMGT3'}])
# Execute independently: each currently raises TypeError.
metrics.car_pace(laps, entries)
metrics.driver_pace(laps)
metrics.pit_stops(laps)

rows = make_laps('1', [100] * 8, pit_in={3})
rows[3]['crossing_finish_in_pit'] = None
laps = normalized(rows)
assert not laps.iloc[3].pit_status_known
stop = metrics.pit_stops(laps).iloc[0]
# Expected unknown; actual value is False.
print(stop.back_to_back)
```

## Final assessment

The new regression suite meaningfully covers the original eight scenarios and all 79 tests pass. It does not establish a complete resolution of #2 or end-to-end unknown-value handling in #5. Correct the nullable-time analytics errors first, then preserve unknown pit status through pit tables/charts. No fixes were implemented in this review.

Not checked: live API error paths, real disk-full/power-loss conditions, visual browser layout, concurrent writers, or unrelated Medium/Low findings. Failure injection and headless dashboard checks were used; Phase 2 was not started.
