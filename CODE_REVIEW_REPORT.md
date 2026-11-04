# Repository code review

Reviewed: 2026-11-04. No source code or tests were changed; no fixes were implemented.

What this repo does: ApexEndurance retrieves OpenWEC timing data, saves raw JSON, normalizes laps into Parquet, and displays pace, drivers, pit entries, and pit-to-pit stints in Streamlit. The review assumes the documented local workflow: one analyst, one ingestion process, historical races, and adding events/classes through YAML. Findings do not assume a public multi-tenant service.

## Review scope and evidence

- Read every application module, CLI, configuration file, test, README, architecture/data dictionary, dependency declaration, and relevant lockfile entries. No AGENTS.md was found in the repository inventory.
- Traced ingestion, raw caching, normalization, classification, analytics, plotting, and dashboard loading. Inspected the installed OpenWEC 0.3.0 client and session resolver.
- `uv run pytest -q`: **39 passed**. `uv run ruff check .`: **passed**.
- Rebuilt tables in memory from the existing Spa raw files: **2,167 laps, 18 cars**, 40 `slow_unexplained` information records and one `pit_time_unreliable` warning. Existing raw/processed files were not overwritten.
- Ran isolated Python probes with synthetic fixtures and temporary directories for empty metrics, malformed fields, missing files/drivers/results, missing out-laps, API resolution failure, and interrupted publication. These probes were not added to the test suite.
- Retrieved the current [OpenWEC OpenAPI schema](https://api.openwec.com/openapi.json) using a read-only HTTP request. Results without `page_size` return the full list; per-car laps return a list; stints accept `car`. The current endpoint paths and parameters used here match that schema. The web reader could not open this URL, so the schema was inspected through Python HTTP instead.
- Severity: **High** = materially wrong analysis, unavailable dashboard, or damaged output/recovery; **Medium** = narrower correctness/reliability failure; **Low** = limited validation/usability defect. No confirmed Critical issue.

## Must fix

### 1. Selecting cars with no pit entries crashes the dashboard

- **Severity:** High.
- **File and lines:** `src/apex/analytics/metrics.py:73-96`; `src/apex/visualization/charts.py:93-94`; caller `app.py:85-87`.
- **Explanation:** `pit_stops()` returns a DataFrame with no columns when there are no entries. `pit_loss()` immediately reads `returned_to_track`, raising `AttributeError`. Reproduced with four green laps and no stop. Streamlit executes tab bodies on a rerun, so the failure is not limited to opening the pit tab.
- **Recommended fix:** Return the declared pit-stop columns even for zero rows and render an empty-state chart/message. Add a no-stop test through the dashboard, including an early-retired car.

### 2. No-clean-lap cases crash pace calculations and omit participants

- **Severity:** High.
- **File and lines:** `src/apex/analytics/metrics.py:29-43`; callers `app.py:65`, `app.py:74`.
- **Explanation:** With no clean laps, `car_pace()` raises `ValueError` during `unstack()` and `driver_pace()` raises `KeyError: median_s`. Reproduced with a one-lap car. When other cars/drivers do have clean laps, the inner merge and left-side join also omit participants with zero clean laps, losing their total-lap information.
- **Recommended fix:** Preserve a stable metric schema and join statistics onto all participating cars/drivers. Represent unavailable pace/rank as null and clean-lap count as zero. Test all-caution data, a one-lap retirement, and one zero-clean participant mixed with normal participants.

### 3. Entire missing cars escape the completeness checks

- **Severity:** High.
- **File and lines:** `src/apex/processing/normalize.py:193-198`, `208-213`; `app.py:38`.
- **Explanation:** A missing lap file is silently skipped. Classification comparisons only inspect cars already present in the lap counts, and the dashboard then removes entries without laps. In a temporary synthetic dataset, deleting `laps_1.json` produced a successful build containing only car 2 and **no quality issues**, although the classification says car 1 completed ten laps. An empty response for that car has the same omission problem.
- **Recommended fix:** Determine expected cars from the configured classes and classification, distinguish zero-lap entries from unavailable timing, and report missing/empty timing for every expected car with completed laps. Require the corresponding stint file explicitly or mark it unavailable. Add missing-file and empty-response tests.

### 4. Missing out-laps merge separate stints and compress lap offsets

- **Severity:** High.
- **File and lines:** `src/apex/processing/normalize.py:97-100`, `116-118`; `src/apex/analytics/metrics.py:49-61`; `src/apex/visualization/charts.py:82`.
- **Explanation:** Stints increment only when the immediately preceding lap is present and is an in-lap. Removing lap 6 after the fixture's pit entry at lap 5 merges laps 1-10 into one stint, despite an observed stop and driver change. `cumcount()` also makes lap 7 position 6 in that merged stint; missing laps elsewhere similarly compress offsets, affecting pace slopes and timeline widths. The existing missing-lap test checks only lap type and misses this error.
- **Recommended fix:** Retain an observed pit boundary across a data gap while leaving the unobserved out-lap uncertain. Compute lap offsets from lap numbers and show missing spans accurately, or suppress affected estimates. Extend the missing-lap regression to assert stint boundaries, lap offsets, and plotting spans.

### 5. Invalid values can become clean laps or invented pit entries

- **Severity:** High.
- **File and lines:** `src/apex/processing/normalize.py:72-78`, `111-114`.
- **Explanation:** Numeric validation accepts booleans because `bool` subclasses `int`, and accepts positive infinity and NaN because it does not check finiteness. `bool("false")` is true, so a malformed pit flag invents a stop. A probe admitted both `True` and positive infinity as clean lap times and converted the string `"false"` to an in-lap. Missing pit flags are silently treated as false.
- **Recommended fix:** Require finite positive real times excluding booleans, validate pit markers as actual booleans, and record absent/invalid marker values as unknown rather than evidence of no stop. Validate string fields before string operations. Add malformed-type and non-finite input tests at the API boundary.

### 6. Interrupted processed writes publish a mixture of generations

- **Severity:** High.
- **File and lines:** `src/apex/processing/normalize.py:247-250`; readers `app.py:15-24`, `36-37`.
- **Explanation:** Tables overwrite the active files sequentially, starting with session metadata. A failure on a later table leaves new metadata with old or truncated data, and a first-run failure leaves an event discoverable before its required tables exist. A simulated failure writing `entries.parquet` left changed session metadata beside the previous laps file. Per-table atomic replacement alone would still allow mixed generations.
- **Recommended fix:** Write and validate a complete generation in a staging directory, then publish it through one atomic generation selector that readers use consistently. Preserve the previous generation on failure. Test a failure partway through publication and verify the old event remains readable.

### 7. Raw manifest writes can destroy restartability

- **Severity:** High.
- **File and lines:** `src/apex/ingestion/openwec_source.py:53-55`, `63-76`.
- **Explanation:** Raw JSON uses a temporary file, but the manifest is overwritten directly. A crash or disk-full error during that write can truncate its JSON; the next `RawStore` constructor then fails decoding it, so the documented rerun recovery cannot proceed even with valid raw files. A refresh also replaces the data before committing matching metadata.
- **Recommended fix:** Atomically replace the manifest from a temporary file and detect/recover data-versus-manifest disagreement before accepting cached files. Test a failed manifest write and the next ingestion attempt, preserving previously valid records.

### 8. Cache identity ignores the resolved session

- **Severity:** High.
- **File and lines:** `src/apex/ingestion/openwec_source.py:57-58`, `78-80`, `88-100`.
- **Explanation:** Cache hits depend only on the logical filename. If an existing event key is corrected to another event/session, ingestion resolves the new session but reuses old `session`, `results`, and lap files without comparing their stored endpoints/parameters. Processing then combines new config labels with old race data. A partially completed refresh can likewise leave accepted files from different fetch generations.
- **Recommended fix:** Check cached endpoint and parameters against the request, bind the store to a resolved session ID, and reject mismatches unless explicitly rebuilding it. Track incomplete refreshes so they cannot be silently accepted. Test changing session under the same key and resuming a failed refresh.

## Should fix

### 9. Narrowing configured classes still processes stale class files

- **Severity:** Medium.
- **File and lines:** `src/apex/processing/normalize.py:174-198`; ingestion filter `src/apex/ingestion/openwec_source.py:96-100`.
- **Explanation:** Ingestion filters requests by `classes`, but processing iterates every classification entry and accepts any existing lap file. After ingesting multiple classes and narrowing config, the old class files remain and their laps still enter metrics, while session metadata claims only the new classes. This is also reproducible by changing the synthetic event to HYPERCAR while leaving LMGT3 files in its raw directory.
- **Recommended fix:** Filter the expected lap-input cars by configured classes in processing, while retaining the full classification as documented. Test broad-to-narrow class changes without deleting raw files.

### 10. Windows manifest hashes do not describe the saved bytes

- **Severity:** Medium.
- **File and lines:** `src/apex/ingestion/openwec_source.py:64-72`; insufficient assertion `tests/integration/test_pipeline.py:21-22`.
- **Explanation:** `write_text()` translates newlines to CRLF on Windows, but SHA-256 is calculated from the original LF string. Existing Spa `session`, `results`, and `race_control` file hashes all failed byte-level verification; hashing newline-normalized text matched. The test only checks that a digest has 64 characters, so it passes despite incorrect provenance.
- **Recommended fix:** Serialize to UTF-8 bytes once, write those exact bytes, and hash the same bytes. Define verification semantics for existing manifests and test `sha256(path.read_bytes())` on Windows as well as other supported platforms.

### 11. Session discovery bypasses the retry policy

- **Severity:** Medium.
- **File and lines:** `src/apex/ingestion/openwec_source.py:36-46`, `88`.
- **Explanation:** `openwec.Session()` performs event/session HTTP lookups internally, outside `get_with_retry()`. The installed SDK defaults to zero retries. Injecting a 429 on the events lookup caused ingestion to fail after one call with no sleep, including on a rerun with cached race files. Current retry tests inject failures only after discovery.
- **Recommended fix:** Apply the bounded transient-error retry policy to session resolution too. Test 429, 5xx, and transport failures on each discovery lookup, and preserve immediate failure for auth/not-found errors.

### 12. Empty classification or missing driver metadata causes an uncontrolled crash

- **Severity:** Medium.
- **File and lines:** `src/apex/processing/normalize.py:175-190`, `200-205`.
- **Explanation:** DataFrames built from empty lists have no columns. An empty results list raises `AttributeError: is_focus`; results whose driver lists are all empty raise `AttributeError: full_name` even with usable lap data. Both were reproduced. Duplicate car/driver keys are also unchecked before a merge that expects one matching driver row, so malformed metadata can multiply laps.
- **Recommended fix:** Validate result shape and required identifiers, construct explicit empty schemas, reject duplicate merge keys, and handle missing driver lists as unmatched metadata. Fail clearly before publication for unusable classification. Add empty results, empty drivers, and duplicate-key tests.

### 13. Dashboard caches never notice ingestion or refresh

- **Severity:** Medium.
- **File and lines:** `app.py:14-24`.
- **Explanation:** `sessions()` has no arguments and neither cached function includes a file revision or expiry. After an initial no-data page, creating processed data does not invalidate the cached empty session list. Adding an event or replacing existing Parquet files similarly leaves results stale on ordinary reruns until caches are cleared or the app restarts.
- **Recommended fix:** Include a published dataset revision in cache keys or provide a clear refresh action that invalidates both caches. Test creating an event and replacing its data between dashboard reruns.

### 14. Missing optional focus rules are reported as a data error

- **Severity:** Low.
- **File and lines:** `src/apex/config.py:16-19`; `src/apex/processing/normalize.py:172-176`, `190-191`.
- **Explanation:** Configuration treats `focus` as optional and defaults it to `{}`, but processing sets every `is_focus` false and unconditionally records `no_focus_cars` as an error. A valid event without focus rules therefore appears to have a failed requirement. A match in an unprocessed class also satisfies this check even though no focus car can appear in the dashboard.
- **Recommended fix:** Only require matches when nonempty focus rules are supplied, and check against the classes actually being analyzed. Test absent/empty focus and a match outside configured classes.

### 15. SQL interpolation breaks valid local paths

- **Severity:** Medium.
- **File and lines:** `app.py:19`, `24`.
- **Explanation:** `load()` inserts a filesystem path inside a SQL string without escaping. A checkout under a directory such as `D:/O'Brien/ApexEndurance-AI` produces invalid SQL and prevents loading the dashboard. The session-file list is also constructed through Python string formatting rather than a database binding. Current inputs are local/config-derived; this is a confirmed quoting defect and an avoidable injection surface, not a demonstrated remote exploit.
- **Recommended fix:** Use DuckDB's file-reading relation API or bound parameters for filenames and filename lists. Test a processed-data root containing an apostrophe.

## WEC interpretation and security assessment

- The current code preserves observed overall classification fields; `class_rank` explicitly ranks median clean pace. It is not the official finishing order, and should not be used as one. No finding claims official class results should be recomputed by lap-time pace.
- Pit-to-pit stints are explicitly defined; drive-throughs, tyre stints, stationary service duration, driver-time compliance, and penalty-adjusted classification cannot be established from the current timing-only implementation. The report does not treat documented absence of these features as an implementation bug.
- The source's ambiguous `Other` flag, line-crossing-only track status, slow-lap threshold, caution pit-loss comparability, and uncontrolled pace trends are already disclosed. No additional official race-control semantics were assumed. Missing data still needs the handling in findings 3-5.
- API keys are sourced from the environment and passed through the SDK header. No committed key was found in the reviewed files; the existing key non-disclosure test passes. YAML uses `safe_load`. No shell execution or public authentication surface exists in the application code reviewed. Input validation, cache provenance, and SQL filename binding are the concrete trust-boundary concerns found.
- The private SDK `_get` dependency is documented and the current uv lock resolves 0.3.0. This is a known compatibility constraint, not an additional finding. NumPy and HTTPX are used directly but currently supplied transitively; no present import failure was observed.

## Test priorities

The existing tests cover normal synthetic ingestion, raw retries, duplicate/negative laps, basic missing-lap warnings, midnight crossing, basic pit estimates, and one healthy dashboard run. They do not protect the failures above. Prioritize no-stop/no-clean dashboard runs; expected-car completeness; missing-out-lap stint boundaries; malformed types; interrupted raw/processed writes; cache session identity; class narrowing; and byte-level manifest verification. Extend existing test files rather than introducing a new framework.

Verdict: The saved Spa dataset passes the current happy-path checks, but empty-data handling and incomplete/mixed datasets can crash the UI or yield misleading race analysis. Fix findings 1-8 first.

Not checked: No full live race re-ingestion, official FIA/ACO classification/rulebook reconciliation, visual browser inspection, dependency vulnerability scan, packaging installation into a clean wheel environment, sustained load test, or multi-process ingestion test. The published API schema and installed SDK were checked; live endpoint reliability and all other event shapes remain unverified. There is no tracked implementation baseline in the current git status (the application files are untracked), so this is a review of the current filesystem, not an attribution or comparison of Claude Code changes.
