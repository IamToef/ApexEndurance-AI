# Phase 2.1 Independent Code Review

Review date: 2026-11-05 (Asia/Bangkok). Scope: the working tree, including uncommitted Phase 2.1 files, and the existing four-event pilot dataset. Reviewer: Codex, independently inspecting implementation, data engineering, QA and motorsport semantics.

## 1. Executive summary

**Final verdict: PASS_WITH_CONDITIONS.** No confirmed Critical or High defect was found in the current per-car next-lap features. The existing dataset is suitable for a narrowly defined, conditional green-lap baseline, subject to the medium-severity conditions below. This is not unconditional approval of the documented race-replay or reproducibility guarantees.

The 10,439-row dataset rebuilt exactly in an isolated temporary directory. All 109 tests passed and Ruff passed. Independent future mutations across all four events preserved earlier feature values. The four real dashboard event selections ran without exceptions.

Five confirmed Medium issues remain: replay ordering across the Spa 2024 suspension, wholesale evaluation exclusion of car #777, incomplete code provenance, trusting existing output without verification, and absence of session-identity isolation across event aliases. None demonstrates current target-to-feature leakage. Resolve them before relying on the affected guarantees; the current fixed-event, immutable-input, per-car baseline can proceed only with those limits explicit.

Application code, tests, configuration and existing datasets were not edited. No model was trained, no ingestion was run and Phase 2.2 was not started.

## 2. Verified implementation claims

- `build_samples` calls `features_at(recs[:i])` (`src/apex/ml/dataset.py:106`). Target lap N is absent from the feature function's input.
- Rolling windows select the last three/five historical green laps; expanding car, driver and stint statistics use the same history. They do not use future stint endpoints.
- `classify_laps` derives the feature-consumed lap type, pit marker and track status from the current and previous observed lap. Its whole-race median affects separate retrospective columns, not these historical feature columns.
- Full classification rank, final time, source stint summaries and race-control period tables are not feature inputs. Metadata uses entry attributes, not finishing position.
- All four configured events have distinct sessions: 672, 682, 762 and 772. The assignments and event dates match the stored splits.
- No fitting or learned preprocessing occurs in Phase 2.1. Train-only fitting is a protocol rule, not an implemented Phase 2.2 safeguard.
- Existing raw-file hashes and all 16 recorded processed-table hashes matched. Exact rebuilt values match the published sample content hash.
- The no-driver classification handling retains an empty driver schema and allows processing/dashboard execution. Spa 2024 driver IDs remain null rather than fabricated.

Claims requiring qualification: elapsed-time replay is not wall-clock chronological at Spa 2024; `code_commit` does not identify the actual ML source; an unchanged manifest does not prove an existing output is intact; duplicate warnings remove all #777 evaluation targets.

## 3. Dataset integrity results

| Event | Session | Split | Processed laps | Samples | Eligible |
|---|---:|---|---:|---:|---:|
| wec_2024_imola_race | 672 | train | 3,056 | 3,038 | 2,305 |
| wec_2024_spa_race | 682 | train | 2,049 | 2,031 | 1,371 |
| wec_2025_imola_race | 762 | validation | 3,239 | 3,221 | 2,714 |
| wec_2025_spa_race | 772 | test | 2,167 | 2,149 | 1,663 |
| Total | | | 10,511 | 10,439 | 8,053 |

Each event contains 18 LMGT3 cars. The 72-row difference is exactly one initial lap per car/event. There are 38 columns: 10 identifiers, 22 feature columns, five target/evaluation columns and split. IDs, class, car/team/vehicle and normalized driver keys are populated. `validate_samples` returns no errors; sample IDs and (event, car, lap) are unique. Targets are positive, prediction elapsed times are nondecreasing within each car and target/previous-lap alignment agrees with the processed tables.

Observed schema: string identifiers/categories; int64 year/session/lap and counters; float64 times, driver ID and nullable laps-since-caution; bool target-quality, target-slow and eligibility labels. Null counts: driver ID 2,031 (all Spa 2024), each general green statistic 107, driver median 376, each stint statistic 1,534, laps-since-caution 948. Neither prediction timestamp has nulls. Empty historical statistics remain null, not zero.

The shared upstream validator converts nonfinite, nonpositive and malformed numeric observations to null. Missing target times and samples immediately after a missing lap are omitted; the existing synthetic tests verify these cases. The current pilot has a sample for every observed lap after lap one. Stint counts derive from observed in-laps, including pit stops without driver changes; they are pit-to-pit stints, not tyre-age or fuel-load measurements. There are zero normalized driver mismatches on eligible targets across all four races. Missing pit observations can still undercount true stints; source coverage is a limitation, not evidence of a current mismatch.

### Duplicate and unusual-source investigation

Raw #777 laps have 184 duplicate keys at Imola 2024 and 130 at Spa 2024. Independent comparison of every field found only `driver_name` differed within each duplicate pair. Timing, flags and pit fields matched. The first copy is retained, so samples are not duplicated, but all these differences are recorded as warnings, which causes finding 2.

Spa 2024 has 14 `elapsed_inconsistent` and 14 `sector_sum_mismatch` warnings around the suspension. For #27: lap 88 elapsed 15,171.203 s / wall clock 62,035.214 s; lap 89 elapsed 15,440.136 s / wall clock 69,290.213 s, while reported lap time is 120 s. The elapsed step is 268.933 s and wall-clock step is 7,254.999 s. These clocks have different suspension semantics. Affected targets are ineligible; last-lap timing is nevertheless retained as observed historical input. It must not be interpreted as uninterrupted physical elapsed time.

Quality totals also correct one statement in the implementation report: Spa 2024 contains **36**, not 130, `slow_unexplained` entries; 130 is its duplicate count. Imola 2024 has 332 such entries. Across the dataset, 412 eligible targets are marked retrospective-slow. Their inclusion is consistent with the current eligibility definition. Long green laps remain possible (eligible maximum 438.748 s at Imola 2024); they must not automatically be interpreted as representative dry pace or removed with a future-informed filter.

The documented implausible Spa 2024 final classification time is outside the feature path. Its exact source interpretation was not externally established. Weather explanations and live endpoint availability were not independently rechecked; cached timing supports anomaly detection, not those explanations.

## 4. Temporal leakage audit

### Independent procedures and results

1. Ran the complete existing suite, including synthetic and real-data point-in-time audits. No skip was reported.
2. Independently reconstructed raw lap fields from each published event. At cut points 2, 20, 50, 88 and 100, replaced all observations at lap >= cut point with lap time 999 s, sectors 333 s, FCY, pit-entry true, a different driver, elapsed `9:00:00.000` and clock `23:59:59.000`. Re-ran `validate_laps` and `classify_laps`, retained known past driver IDs, rebuilt samples with the actual event entries/session, and compared sample ID plus all 22 feature columns for lap <= cut point using `pandas.testing.assert_frame_equal`. **All 20 event/cut-point checks passed, covering all cars.** Targets and evaluation labels were intentionally excluded from equality checks.
3. Independently removed future laps at cut points 20, 88 and 100 and compared all feature columns for retained samples in all four events. This checks that extending the history cannot rewrite already emitted features.
4. Negative control: temporarily injected target-lap time into `last_lap_s` in memory at the sample-builder boundary and ran the existing mutation assertion. The assertion detected the target access. No source or test file was modified.

The experiment does not prove a live API never revises old observations: immutable end-of-race exports do not contain original publication latency or correction history. It demonstrates point-in-time safety with respect to the observations represented in these snapshots.

### Feature and label boundary

`target_lap_time_s`, `target_lap_type`, `target_quality_issue`, `target_slow_retrospective` and `eval_eligible` are absent from `FEATURE_COLUMNS`. Future pit stops/cautions and full-race medians cannot enter the current feature computation. Changing future observations can legitimately change retrospective target labels; that is not feature leakage.

Eligibility is an outcome-conditioned evaluation subset. It is not a flag available at prediction time, and metrics on this subset do not measure unconditional next-lap forecasting or pit/caution prediction. Never feed these five columns to a model, and never silently exclude retrospective-slow targets to improve headline errors. Use the explicit feature allowlist. Circuit is an identifier column and must be deliberately selected if used; it is not currently in the 22-column feature list.

Prediction clocks exactly equal the previous observed crossing's clocks. This proves record alignment, not data delivery availability. Driver IDs are joined from final results using car/name; the ID itself is not a performance outcome, but a replay assumes the matching entry roster existed beforehand. No live roster/latency feed is present.

## 5. Evaluation split assessment

Actual split chronology is correct: Imola 2024 -> Spa 2024 -> Imola 2025 -> Spa 2025. No current session is shared between partitions. Fold 1 trains on Imola 2024 and evaluates Spa 2024; fold 2 trains on both 2024 events and evaluates Imola 2025. Final test training includes all development events and evaluates Spa 2025 only after model selection.

The first fold introduces a previously unseen circuit; later folds mix circuit, season and conditions changes. This is a useful stress test, not an estimate with many independent races. Compare errors per event/circuit and against a trailing-history baseline. Circuit encoding must handle unseen categories. Any target normalization or imputation must use training data or strictly prior within-race observations, never held-out full-race summaries. No Phase 2.1 preprocessing violates this rule because none is fitted.

A frozen per-car model can consume prior held-out race observations as online history; this does not constitute fitting on the test set. Online model updates require waiting until each target is actually observed. Sorting on Spa's source elapsed clock cannot provide that guarantee (finding 1). The test data was inspected only for integrity/leakage, with no model selection or metrics optimization.

## 6. Test execution results

| Check | Result |
|---|---|
| `uv run pytest` | 109 passed in 21.90 s; no failures/skips reported |
| `uv run ruff check .` | All checks passed |
| Independent future mutations | All four events, five cut points, all cars passed |
| Prefix truncation | All four events, three cut points passed |
| Deliberate target-access negative control | Leakage assertion failed as expected |
| Temporary independent rebuild | Exact DataFrame equality with published samples |
| Processed manifest input SHA-256 checks | All 16 matched |
| Raw cached manifest SHA-256 checks | All event entries matched; legacy CRLF normalization accepted as ingestion does |
| Real dashboard AppTest | All four event selections, zero exceptions |

Rebuilt content SHA-256: `3e736de6e94f68ab97fe02c4ecaa3f790bd390528c758bd852f7c16cc9e63059`.

Regression coverage includes the original 92 tests, synthetic ingestion/cache/generation publication, analytics and dashboard cases. No live network ingestion was needed. Independent probes ran through PowerShell here-strings piped to `uv run python -`; build/corruption probes used `tempfile.TemporaryDirectory`, never the existing output path.

## 7. Prioritized findings

### 1. Medium ? Elapsed-time sorting does not reproduce chronological race replay (confirmed)

**Location:** `src/apex/ml/dataset.py:77`; `docs/PHASE_2_1_IMPLEMENTATION_REPORT.md:93`.

**Evidence:** Sort Spa 2024 samples by `prediction_elapsed_s`, then take `prediction_time_of_day_s.diff()`. One reversal exceeds one second; the largest is -6,977.173 s. Consecutive rows include `wec_2024_spa_race|682|91|90` (elapsed 15,218.313, clock 69,068.390) followed by `wec_2024_spa_race|682|777|89` (elapsed 15,227.206, clock 62,091.217).

**Impact:** The claimed race-wide replay can process a post-resumption prediction before a pre-suspension crossing. This does not change existing per-car features, but would invalidate shared online state or online training/evaluation ordered by that clock.

**Recommended fix:** Define replay ordering on validated unwrapped crossing time, retaining the original source elapsed value under an accurately documented meaning. Validate cross-car chronology around suspensions. Until then restrict replay to independent per-car histories and frozen models; do not claim race-wide availability order from elapsed time.

### 2. Medium ? Casing-only duplicates remove an entire car from evaluation (confirmed)

**Location:** `src/apex/processing/normalize.py:121`; `src/apex/ml/dataset.py:88`; `src/apex/ml/dataset.py:111`.

**Evidence:** All 184/130 duplicate pairs differ only in driver-name casing. They receive warning severity as conflicting duplicates. Every #777 sample in both 2024 events has `eval_eligible = false` (zero eligible rows), including otherwise green laps.

**Impact:** The reported eligible counts are correct for the implemented policy, but the cohort systematically excludes this car for a semantically irrelevant difference. A baseline trained/evaluated on eligible rows loses valid coverage, and performance comparisons can be biased by that selection.

**Recommended fix:** Compare duplicate driver identity after the same case/space normalization already used for driver keys; retain warnings for meaningful conflicts. Rebuild under a new dataset version and record the eligibility-count change. Add a casing-only duplicate regression case.

### 3. Medium ? Manifest commit cannot reproduce the code that built v1 (confirmed)

**Location:** `src/apex/ml/build.py:85`; `src/apex/ml/build.py:94`.

**Evidence:** Manifest `code_commit` is `60d56e2168c25b4798300385c5966ca87943a781`. `git ls-tree -r --name-only HEAD src/apex/ml` returns no ML files. The ML source and tests are untracked, and normalization/configuration changes are uncommitted. Checking out the recorded commit therefore cannot run this build.

**Impact:** Processed-input provenance is strong, but exact source provenance is incomplete. The successful rebuild proves reproducibility in this working environment only. Raw cache manifests are also mutable and are not pinned directly in the ML manifest.

**Recommended fix:** Record committed implementation identity, or hashes of the actual source plus a dirty-tree marker and environment/lock identity. Preserve/pin the corresponding raw provenance manifest where long-term source traceability is required. Do not describe a base commit as the complete build identity.

### 4. Medium ? Rebuild trusts the old manifest without verifying stored artifacts (confirmed)

**Location:** `src/apex/ml/build.py:109`?`112`.

**Evidence:** In an isolated temporary output, built a dataset, changed row zero `last_lap_s` to 123456 in `samples.parquet`, retained its original manifest, and called `build` again. It returned successfully with the corrupted value still present. Missing samples/splits are likewise not read on this return path. No existing dataset was touched.

**Impact:** The build can report reproduced content while consumers read different or missing files. The current v1 is intact by independent comparison, but repeated build success alone is not a reliable integrity check. Changes to source provenance or split metadata can also be bypassed when sample values remain identical.

**Recommended fix:** Before returning an existing output, verify required artifacts and compare the stored sample hash with the recomputed hash; verify relevant manifest/split metadata as well. Refuse inconsistent output and require a new version or explicit replacement. Add a corrupted-output regression case.

### 5. Medium ? Split isolation validates event names, not session identity (confirmed guardrail gap; current pilot unaffected)

**Location:** `src/apex/ml/build.py:69`; `src/apex/ml/build.py:82`; `src/apex/ml/dataset.py:129`.

**Evidence/reproduction:** Publish the same underlying session under two distinct event keys, using each matching key in its session table. Assign the earlier-listed alias to train and the other to test at the same `session_at`. Event-key validation passes; `make_splits` permits equal starts; `validate_samples` only checks that one event key does not contain multiple sessions. It never checks that a session is present under multiple event keys. Thus identical race observations can cross partitions with different sample IDs. This follows directly from the checks; no duplicate alias was found in v1.

**Impact:** A future config alias/copy error could produce optimistic held-out metrics without a build error, violating the stated session-isolation guarantee.

**Recommended fix:** Enforce uniqueness of the source session identity across configured event keys before constructing splits (include series/year if session IDs are not globally unique). Add an alias-session rejection test.

### Documented limitations and potential risks, not additional confirmed leakage defects

- Four races and two circuits are insufficient for broad generalization; one test race has high event-level uncertainty.
- Flags are only observed at crossings; a lap ending green may have encountered a caution earlier. Conditional labels represent this source definition, not guaranteed uninterrupted green running.
- Entry roster timing, API latency and retrospective source corrections cannot be proven from completed-race exports.
- Missing weather, traffic, tyre and fuel measurements prevent causal degradation analysis. Do not fabricate these variables.
- General missing-history or invalid-clock inputs need care: `validate_samples` does not reject null prediction clocks or check every schema/identity constraint. Current timestamps are complete, and upstream invalid numeric handling is tested.
- `make_splits` sorts timestamp strings, sufficient for the current uniform format, not a robust contract for arbitrary offsets/formats. Current chronology is verified.
- Builder publication removes an old output before renaming staging (`src/apex/ml/build.py:122`); explicit overwrite is not atomic like Phase 1 publication. Concurrent writers are not validated. Review assumes one local writer and no overwrite during consumption.

## 8. Final verdict and conditions

**PASS_WITH_CONDITIONS.** There is no unresolved confirmed Critical or High issue in the current dataset's per-car feature computation. It supports baseline development for the documented conditional green-lap task, not unconditional race forecasting.

Conditions: preserve an exact implementation/environment identity; use the explicit feature allowlist and train-only preprocessing; acknowledge or correct #777 cohort exclusion; verify artifacts independently rather than trusting no-op rebuild success; use validated clock chronology for race-wide replay; enforce session identity before adding/aliasing events. Fixes and any revised dataset version require separate authorized work. Do not overwrite v1 to hide the cohort/provenance change.

Not checked: live API availability, publication latency, source corrections, external weather claims, model training/performance or Phase 2.2 behavior. Risk: current replay/provenance guarantees are narrower than the implementation report states.
