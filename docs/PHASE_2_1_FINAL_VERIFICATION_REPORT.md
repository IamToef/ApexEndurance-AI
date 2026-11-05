# Phase 2.1 Final Fix Verification

Date: 2026-11-05 (Asia/Bangkok). Independent reviewer: Codex. Scope: the actual working tree, published v1/v2, source inputs, and tests. The original review, fix report and implementation report were read; claims below distinguish observed evidence from historical assertions.

## 1. Executive summary

**Final verdict: PASS_WITH_CONDITIONS.** Four findings are VERIFIED_FIXED. Finding #4 is PARTIALLY_FIXED: ordinary value corruption, missing files and edited metadata are rejected, but a Parquet file with a renamed feature column is silently accepted by a complete rebuild. The current published v2 has the correct schema and reproduces exactly, so this is a Medium integrity guardrail defect, not evidence of contaminated current data or a blocking Critical/High regression.

All 121 tests passed; Ruff passed. Independent mutation probes on every car in all four events found no target-to-feature leakage. Real dashboard checks passed on all four events. No application code, tests, configuration or existing dataset was changed; all destructive probes used temporary directories. No ingestion, model training, Phase 2.2 implementation, commit or push was performed. Only this Markdown report was created.

The fix report's blanket statement that all five findings are resolved is not fully supported. Do not treat the no-op build path as a complete schema-integrity check until the remaining #4 gap is closed. For baseline work with this independently validated v2, use the explicit feature allowlist and verify the consumed schema.

## 2. Status of all five findings

| Original finding | Status | Independent result |
|---|---|---|
| #1 Chronological race replay | VERIFIED_FIXED | Clock-ordered replay is chronological across the Spa suspension; ambiguity is explicitly withheld |
| #2 Duplicate lap handling | VERIFIED_FIXED | Casing/spacing-only duplicates are informational; true conflicts remain warnings; #777 regained 243 eligible targets |
| #3 Dataset provenance | VERIFIED_FIXED | Actual source/lock/raw-manifest hashes and environment match; uncommitted implementation is identified as dirty |
| #4 Artifact integrity | PARTIALLY_FIXED | Value/file/metadata corruption fails closed, but a renamed feature column is accepted |
| #5 Session identity isolation | VERIFIED_FIXED | Same-session aliases are refused before output publication; valid four-event build succeeds |

### Finding #1 ? VERIFIED_FIXED

**Locations:** `src/apex/ml/dataset.py:117`, `src/apex/ml/dataset.py:124`, `src/apex/ml/dataset.py:176`; replay instructions at `src/apex/ml/build.py:57`.

`replay_seq` is calculated from unwrapped `prediction_time_of_day_s`, with deterministic car/lap tie breaking. It is outside `FEATURE_COLUMNS`. The source `prediction_elapsed_s` is retained as a source-clock feature, not used as the cross-car ordering key. The new split rules explicitly forbid ordering across cars by source elapsed time.

Independent checks sorted each event by replay sequence and checked increasing crossing clocks and per-car lap order. All sequence values are populated and unique in each current event. Minimum successive clock steps: Imola 2024 0.003 s, Spa 2024 approximately 0.001 s, Imola 2025 0.007 s, Spa 2025 0.019 s. The original v1 elapsed-time reversal remains an anomaly of that source clock; v2 orders the crossing records correctly instead of altering elapsed values to guess a continuous clock.

Independent synthetic ambiguity probes through `replay_seq` produced: one missing clock -> one null sequence; one backward clock -> all nine rows of that car withheld; first-crossing spread above one hour -> all 18 rows withheld; cross-car equal clocks -> deterministic unique ordering. The existing suspension, ambiguous-clock and invalid-order regression tests also passed.

**Remaining limits:** whole-event validation can withhold a car's earlier ordering metadata after a later bad clock. This is acceptable only because replay sequence is offline ordering metadata, never a model feature. Missing/untrusted rows have no guaranteed replay position and must be explicitly excluded or handled by a consumer. Equal crossing clocks do not establish a physical causal order within the tie. The one-hour threshold is a conservative heuristic; absolute timezone, publication latency and source correction history remain unknown. This verifies the pilot's suspension behavior, not all possible midnight/clock faults.

### Finding #2 ? VERIFIED_FIXED

**Locations:** `src/apex/processing/normalize.py:58`, `src/apex/processing/normalize.py:128`, `src/apex/processing/normalize.py:133`, `src/apex/processing/normalize.py:314`; `src/apex/ml/dataset.py:37`.

Duplicate comparison now removes `driver_name` for the exact other-field comparison and compares that name using shared case/space normalization. The original first observation is retained. The same normalizer is used for driver matching and ML driver keys.

Independent input with an otherwise equal duplicate using `  ANN   ALPHA ` generated `info` with the casing/spacing explanation; a duplicate with lap time 999 s generated `warning` / conflicting duplicate. Existing different-driver and lap-time-conflict regression cases passed. Thus normalization does not suppress meaningful timing or identity conflicts.

Actual v2 #777 eligible targets: Imola 2024 **147**, Spa 2024 **96**, versus zero in v1. The sample set and all feature values are unchanged. New processed-input manifests retain exactly the original lap-table hashes for both 2024 events; only their quality-table hashes differ among the four ML input tables.

**Remaining limits:** accents/spelling variants are not merged. Source stint duplication remains a car-level warning. These limitations are accurately documented and do not undo the casing fix.

### Finding #3 ? VERIFIED_FIXED

**Locations:** `src/apex/ml/build.py:24`, `src/apex/ml/build.py:71`, `src/apex/ml/build.py:82`.

v2 records hashes for ML build/dataset code, normalization, configuration module, build CLI, pyproject and uv.lock. Its separate config hash pins `configs/ml_dataset.yaml`. It also records Python/package versions, raw-manifest hashes, processed-generation names/table hashes and the per-event `(series, year, session_id)` identity.

Independent recomputation of `provenance(...)` matched the published provenance exactly, including every source hash, raw-manifest hash and environment entry. All 16 processed-input table SHA-256 values matched. The recorded Git HEAD remains `60d56e2168c25b4798300385c5966ca87943a781`, but `source_clean_at_head` is **false**, and modified/untracked source files are listed. The manifest no longer represents that old commit as the complete implementation.

Environment verified: Python 3.11.16; pandas 3.1.0; numpy 2.4.6; pyarrow 26.0.1; pyyaml 6.0.3; openwec 0.3.0. Independent temporary rebuilding reproduced the published DataFrame exactly.

**Remaining limits:** hashes identify source but cannot recover uncommitted bytes; preserve or commit the matching source separately. Raw manifests are pinned by hash rather than archived inside the dataset. The reuse comparison intentionally ignores `provenance.git`, so verification authenticates the hashed source/environment fields, not the truth of every historical Git annotation. The environment block is a useful reproducibility identity, not a full hardware/OS execution snapshot.

### Finding #4 ? PARTIALLY_FIXED

**Locations:** `src/apex/ml/build.py:33`, `src/apex/ml/build.py:99`, `src/apex/ml/build.py:107`, `src/apex/ml/build.py:174`.

`verify_existing` now reads stored samples and compares their content hash against the stored manifest, compares splits, and compares all other manifest fields except the Git block. These checks fix the original edited-value reproduction.

Independent failure injection into temporary copies produced:

| Damage | Result |
|---|---|
| Row-zero `last_lap_s = 123456` | Rejected: stored sample hash mismatch |
| Missing samples.parquet | Rejected: missing file |
| Missing manifest.json | Rejected: missing file |
| Missing splits.json | Rejected: missing file |
| Unreadable Parquet bytes | Rejected by ArrowInvalid |
| Invalid manifest JSON | Rejected by JSONDecodeError |
| Manifest row count edited | Rejected: manifest field differs |
| Split file replaced with empty object | Rejected: splits differ |
| Feature column renamed, values unchanged | **Accepted: no integrity problems reported** |

**Confirmed remaining Medium defect:** `content_hash` hashes row values with `pd.util.hash_pandas_object`, which does not bind the column names. `verify_existing` never compares the loaded schema with the expected dataset schema.

Full-build reproduction, entirely in a temporary directory:

```python
shutil.copytree("data/ml/v2", temporary_root / "v2")
p = temporary_root / "v2" / "samples.parquet"
x = pd.read_parquet(p).rename(columns={"last_lap_s": "wrong_name"})
x.to_parquet(p, index=False)
build(out_root=temporary_root)  # returns successfully
assert "last_lap_s" not in pd.read_parquet(p).columns
```

Observed output: `FULL_BUILD_WRONG_SCHEMA_ACCEPTED True`, `LAST_LAP_FEATURE_MISSING True`. This is a genuine schema change after Parquet round-trip, not merely a DataFrame metadata alteration.

**Impact:** build success can still vouch for an output that lacks a required model input or mislabels values. A feature allowlist consumer will fail when selecting the missing column; consumers relying on column positions may misinterpret data. Current v2 is not affected: exact independent rebuild and schema comparison passed. Severity remains Medium because this requires output alteration; no current target contamination or broad execution failure was found.

**Recommended minimal fix:** compare stored columns/order/dtypes with the expected rebuilt schema, or bind that schema into the content fingerprint, before accepting reuse. Add a renamed-column regression case. Keep value-hash and manifest checks. Do not claim arbitrary schema corruption is covered by the existing four damage cases.

Malformed JSON/Parquet fails safely but propagates parser exceptions rather than the usual actionable FileExistsError. The documented overwrite-repair path does not catch those parser errors before checking overwrite; this is a recovery/usability limitation, not silent acceptance. No repair of real datasets was attempted.

### Finding #5 ? VERIFIED_FIXED

**Locations:** `src/apex/ml/build.py:136`, `src/apex/ml/build.py:140`; `src/apex/ml/dataset.py:163`.

The builder refuses repeated `(series, year, session_id)` identity under different event keys. The sample validator also refuses a session ID spanning multiple keys. Independent reproduction copied the actual Imola 2024 generation into two temporary event directories, changed only each session table's event key, and assigned `original: train`, `alias: test`. The build raised:

`ValueError: alias (test) and original (train) are the same source session ('WEC', 2024, 672); list each session only once`

No output directory was published. Existing session-alias regressions passed. The independent valid four-event rebuild succeeded, with distinct sessions 672/682/762/772, so the guardrail does not break the pilot configuration.

**Remaining limits:** it cannot recognize copied observations presented by a source as genuinely different session IDs. The sample-level check uses session ID alone, more conservatively than the builder's composite identity; this is safe for the current WEC scope but may need alignment if other series reuse numeric IDs.

## 3. Dataset v1/v2 integrity comparison

| Event | Split | Samples v1/v2 | Eligible v1 | Eligible v2 |
|---|---|---:|---:|---:|
| wec_2024_imola_race | train | 3,038 / 3,038 | 2,305 | 2,452 |
| wec_2024_spa_race | train | 2,031 / 2,031 | 1,371 | 1,467 |
| wec_2025_imola_race | validation | 3,221 / 3,221 | 2,714 | 2,714 |
| wec_2025_spa_race | test | 2,149 / 2,149 | 1,663 | 1,663 |
| Total | | 10,439 / 10,439 | 8,053 | 8,296 |

v2 split totals: train 5,069 rows / 3,919 eligible; validation 3,221 / 2,714; test 2,149 / 1,663. Chronological event assignments and replay folds are unchanged. Each event still represents 18 cars.

Independent column-by-column comparison found exactly these meaningful sample changes:

- v2 adds nullable Int64 `replay_seq`, bringing the schema from 38 to 39 columns. It is not a feature.
- `target_quality_issue` changes on 311 rows, true -> false, all #777 in 2024.
- `eval_eligible` changes on 243 rows, false -> true, all #777 in 2024. Remaining quality-label changes belong to targets still excluded by lap type or other eligibility conditions.
- Sample IDs, target times, target types, retrospective-slow labels, all 22 features and split assignments are identical. No feature was added or removed.
- v2 manifest replaces the old `code_commit` identity with provenance, adds composite session identity, and pins new 2024 quality generations. `splits.json` adds the corrected replay rule. Configuration selects v2.

The published v2 passes `validate_samples` with no errors. Target/feature values, historical pit/stint/caution handling and driver identity are unchanged from the independently reviewed v1 features. Relevant missing-time, gap, pit-boundary and caution tests all pass; no retrospective label is in the feature allowlist.

Content hashes independently verified:

- v1: `3e736de6e94f68ab97fe02c4ecaa3f790bd390528c758bd852f7c16cc9e63059`
- v2: `38fa721ad5dd080ec8e367f067a410b0df85d24326312ad575c38e5dd2ae79d3`

A fresh v2 build into `TemporaryDirectory` matched the published DataFrame with `pandas.testing.assert_frame_equal`; a second build of that temporary output verified successfully.

### Preservation evidence

Both version directories and all three files remain present. SHA-256 snapshots of all six published files before and after the independent build/failure-injection probes were identical. The v1 content hash also matches the original independent review, and its original manifest/split metadata remains readable.

Current v1 byte fingerprints:

| File | SHA-256 |
|---|---|
| manifest.json | `8a67cf73680d7d48829c9a0b47927cc82f2e6011b89c0c70d3553e63e29fda8b` |
| samples.parquet | `0cd0a51ecb0b4fc01281f322d34b7c5df9ca0a83fb80d890406a3391466d7cdb` |
| splits.json | `6d01e9322f0b469802e2691ffa9eabe9e0360ef7d194dd9793135fb92ae82dfd` |

The earlier review recorded v1's value hash, not these three historical byte fingerprints. Thus logical preservation since the original review and byte preservation during this verification are independently supported; the fix author's stronger before/after byte-preservation claim cannot be independently reconstructed for the entire intervening fix session from that earlier report alone.

## 4. Temporal leakage verification

Independently re-ran mutation probes on all cars in all four actual published events, at cut points **2, 20, 88 and 100**. For every lap >= each cut point, changed lap time to 999 s, sectors to 333 s, driver to a new name, flag to FCY, pit flag to true, source elapsed to `9:00:00.000` and crossing clock to `23:59:59.000`. Re-ran upstream validation/classification, restored the same known historical driver-ID join, and rebuilt the samples using each actual entries/session table.

Compared sample IDs and all 22 `FEATURE_COLUMNS` for predicted laps <= the cut point using exact pandas frame assertions. **All 16 event/cut-point checks passed.** Changing the target lap itself therefore did not change that sample's features. Existing synthetic and real-data mutation tests also passed in the full suite.

The sample builder still calls `features_at(recs[:i])` at `src/apex/ml/dataset.py:106`. Full-race median/slow labels, future pit stops, future cautions, classification outcomes and retrospective eligibility are not model inputs. Replay order may depend on later clock validation, but remains outside that feature boundary.

Evaluation is conditional on retrospectively observed normal green laps. Eligibility is unavailable at forecast time; it must never be a predictor. `target_slow_retrospective` is likewise prohibited as a feature or a hidden future-informed cleanup filter. Any future preprocessing must fit only on training events. No model or preprocessing fit was run in this review.

## 5. Pytest, Ruff and compatibility results

| Check | Independent result |
|---|---|
| `uv run pytest` | **121 passed in 24.90 s**, no failures/skips reported |
| `uv run ruff check .` | **All checks passed** |
| Current dataset schema/value comparison | Exact temporary rebuild match |
| All recorded processed-table hashes | 16/16 match |
| Code/environment/raw-manifest provenance | Exact match to current v2 manifest |
| Future-observation feature mutations | 16/16 event/cut-point assertions pass |
| Alias-session build injection | Rejected before publication |
| Artifact failures | Eight malformed/missing/value/metadata cases rejected; renamed schema accepted |
| Real `streamlit.testing.v1.AppTest` | All four event selections: zero exceptions, zero UI errors |

The full suite includes Phase 1 ingestion/publication, processing, analytics and dashboard compatibility cases. The real dashboard was also driven through all four pilot events independently. No new Critical or High regression was demonstrated. Existing tests do not cover the schema-only corruption case in finding #4, explaining why their green result is insufficient for unconditional acceptance.

## 6. Remaining limitations

1. **Medium confirmed defect:** existing-output acceptance does not verify schema. Close this gap or independently assert the exact schema before consuming reused datasets. This is the condition preventing a PASS verdict.
2. Continuous wall-clock race ordering uses crossing timestamps, not API-delivery timestamps. Untrusted clocks yield null ordering; timezone/latency/correction history cannot be inferred from static exports.
3. Four races, two circuits and one final test race give limited generalization evidence. Circuit handling and train-only preprocessing remain implementation obligations for later work, not validated model performance.
4. Driver-name normalization handles case/space only. Missing fuel, tyres, weather and traffic preclude causal tyre-degradation claims. Flags at crossings do not establish uninterrupted green running.
5. Uncommitted source hashes identify but do not restore the implementation. Preserve the source/lock bytes matching the manifest. No live source re-ingestion or external weather verification was needed.
6. Explicit overwrite remains remove-then-rename and assumes one writer. Malformed-artifact parser errors are fail-closed but do not provide the same repair flow as valid-format mismatches. No production overwrite or concurrency test was performed.

## 7. Final verdict

**PASS_WITH_CONDITIONS** ? four findings independently verified fixed; artifact integrity partially fixed. Current v2 is internally consistent, reproduces exactly, retains safe historical features and has the expected recovered #777 cohort. There is no demonstrated blocking Critical/High defect in that validated dataset.

Before relying on build success as an integrity guarantee, address the schema-blind reuse path or enforce an independent exact schema assertion at consumption. Keep retrospective labels and replay sequence out of predictors, and use replay sequence only for trusted clock rows. The fix report should not be read as unconditional closure of all five findings.

Not checked: model performance/training, live API latency or historical source corrections, exhaustive clock faults, concurrent writers or Phase 2.2 behavior. Application code and existing data were left unchanged.
