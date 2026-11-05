# Phase 1 UAT — 2025 WEC Spa Race

Date: 2026-11-04 (automated), 2026-11-05 (manual). Final decision: **APPROVED_WITH_LIMITATIONS**.

Automated checks before this UAT: **92 tests passed and Ruff passed**.

The existing data and headless dashboard pass the functional checks below. Unconditional signoff is withheld because the saved source records disagree about #81's fastest lap, and browser visual inspection was unavailable. This report does **not** certify official FIA accuracy.

## Dataset and verification boundary

- Source: existing `data/raw/wec_2025_spa_race/` JSON and manifest; session **772**, Race, recorded session time `2025-05-10 14:00:00+00`.
- Published generation: `data/processed/wec_2025_spa_race/gen-20261104T042445193430-ba156f/`, resolved from `CURRENT`.
- Loaded all eight Parquet tables and independently rebuilt them in memory from raw files. Every published table equals the current rebuild, ignoring storage dtype differences. No new generation was published to the original dataset.
- Raw manifest state is complete and identifies WEC / 2025 / SPA FRANCORCHAMPS / Race / session 772. All **39 raw files** pass the implemented legacy newline-normalized hash verification. Their hashes are legacy hashes, not byte-exact hashes of the Windows CRLF files. This is internal provenance consistency, not independent source authenticity.
- Existing data contains **36 classification entries**, **18 LMGT3 cars with timing**, **2,167 laps**, **139 observed pit entries**, and **157 pit-to-pit stints**.
- Independent scalar checks used saved raw lap records, Python duration parsing, statistics and raw pit/flag observations, rather than calling the production classifier to calculate expected results. JSON comparisons used explicit UTF-8 decoding.

## Acceptance results

| ID | Check | Status | Evidence |
|---|---|---|---|
| UAT-01 | Data loading and current-generation consistency | PASS | All eight tables load and match an in-memory rebuild. |
| UAT-02 | Corvette identification and lap completeness | PASS | #33 and #81 are TF Sport Corvette Z06 LMGT3.R LMGT3 entries; each has contiguous laps 1–136, agreeing with saved results. |
| UAT-03 | Lap times, sectors and elapsed calculations | PASS | Raw fields equal processed fields across all 18 cars. Maximum sector-sum difference is approximately `1.14e-13 s`; maximum elapsed-step difference is `3.41e-12 s`, both floating-point rounding only. |
| UAT-04 | Clean-lap implementation | PASS | Independent implementation of the documented precedence and 105% rule matches every car's clean-lap set. There are 1,623 clean laps. |
| UAT-05 | Pit-entry and stint calculations | PASS | All pit-entry locations, offsets and loss arithmetic agree with saved observations. All 157 stint start/end boundaries agree with saved OpenWEC source-stint tables. |
| UAT-06 | Corvette versus LMGT3 pace | PASS | Independent medians/ranks agree for all 18 cars; 108 checks of best/median/mean/sample standard deviation/IQR/CV also pass. |
| UAT-07 | Classification versus pace rank | PASS | Source overall positions remain separate from median-pace ranks. The dashboard puts ranks under Pace comparison, not a final-results view. |
| UAT-08 | Missing-data messages | PASS | On temporary copies of the real raw dataset, missing #33 timing gives an explicit #33 error and removes it from selectable timing; all timing missing gives a named error and a no-usable-data fallback. No exceptions. |
| UAT-09 | Dashboard filtering and smoke execution | PASS | Default view, every one of 18 single-car selections, Corvette pair, rival #21, both zoom states and empty selection run without exceptions. Driver/stint/pit tables respect the selected cars. |
| UAT-10 | Chart structure and labels | PASS | Headless output has six tabs, five charts and seven tables. Pace plot has 18 ordered traces, both Corvettes blue and rival #21 muted; chart titles/caveats are present. |
| UAT-11 | #81 fastest-lap agreement between source tables | FAIL | Results say 141.662 s, lap 104; lap timing contains 141.623 s, lap 106. The reason is unresolved. |
| UAT-12 | Actual browser visual inspection | NOT_VERIFIED | Browser discovery returned no browser surfaces and `The browser access host is unavailable`. No screenshot/layout claim is made. |
| UAT-13 | Official FIA/ACO reconciliation | NOT_VERIFIED | No independent official classification, deleted-lap decision, race-control/penalty record or official lap-analysis reconciliation was performed. |

PASS means the executed check agreed with the stated implementation/source criterion. FAIL means observed evidence contradicts a criterion. NOT_VERIFIED means the evidence was unavailable or the check was not performed. An internal consistency PASS is not an official sporting validation.

## Corvette source records and pace

| Field | #33 | #81 |
|---|---|---|
| Team / vehicle | TF Sport / Corvette Z06 LMGT3.R | TF Sport / Corvette Z06 LMGT3.R |
| Drivers from saved classification | Ben Keating; Jonny Edgar; Daniel Juncadella | Tom Van Rompuy; Rui Andrade; Charlie Eastwood |
| Saved overall finishing position | 27 | 28 |
| LMGT3 order derived from saved overall positions | 13 | 14 |
| Laps, raw and processed | 136 | 136 |
| Final elapsed = saved classification total | 21,732.966 s | 21,738.672 s |
| Clean laps | 101 | 102 |
| Median clean lap | 143.480 s | 143.337 s |
| Median-pace rank among 18 LMGT3 cars | 16 | 14 |
| Gap to class-best median | 1.748 s | 1.605 s |
| Best included clean lap | 141.911 s | 141.623 s |
| Fastest lap in saved classification | 141.911 s, lap 118 | 141.662 s, lap 104 |
| Observed pit entries / derived stints | 9 / 10 | 10 / 11 |
| Observed driver changes at entries | 2 | 2 |
| Entries involving non-green crossing flags | 2 | 5 |
| Back-to-back entries | 1 | 1 |

The class-best clean median is **#21, 141.732 s**. #81 is 0.143 s quicker than #33 by the implemented median measure. #33 demonstrates why finishing order and pace ranking must stay separate: its source-derived LMGT3 order is 13, while its pace rank is 16. These are different questions, not a ranking error. Derived class order here is not a claim of independently verified official class classification.

Independent median-pace order: **21, 77, 88, 78, 27, 92, 10, 54, 61, 46, 85, 87, 60, 81, 59, 33, 95, 31**.

## Lap classification and pit/stint evidence

| Lap type | #33 | #81 | All LMGT3 |
|---|---:|---:|---:|
| Start | 1 | 1 | 18 |
| Green before unexplained-slow exclusion | 103 | 105 | 1,663 |
| In-lap | 9 | 10 | 139 |
| Out-lap as primary type | 8 | 9 | 131 |
| Caution or other | 12 | 8 | 164 |
| After caution | 3 | 3 | 52 |
| Unexplained slow, excluded from green counts above | 2 | 3 | 40 |
| Clean, after that exclusion | 101 | 102 | 1,623 |

The last two rows are subsets/derived counts, not additional lap types to add to the totals. In-lap takes precedence over out-lap for consecutive pit entries, explaining why the primary-type out-lap counts are smaller.

- **#33 pit-entry laps:** 20, 21, 30, 43, 63, 73, 86, 108, 128.
- **#33 stint ranges:** 1–20; 21–21; 22–30; 31–43; 44–63; 64–73; 74–86; 87–108; 109–128; 129–136.
- **#81 pit-entry laps:** 20, 21, 31, 49, 69, 73, 87, 91, 99, 119.
- **#81 stint ranges:** 1–20; 21–21; 22–31; 32–49; 50–69; 70–73; 74–87; 88–91; 92–99; 100–119; 120–136.

All real-data stint missing-lap counts are zero. Boundaries agree with the source-derived `stints_33.json` and `stints_81.json`, and the same comparison passed for all other timed LMGT3 cars. This validates a pit-to-pit segmentation, not fuel/tyre strategy or official service-stop counts.

## Inconsistency requiring manual resolution

**UAT-11 — #81 fastest lap: FAIL, unresolved source inconsistency.**

- `data/raw/wec_2025_spa_race/results.json:1087` identifies car 81; `:1096-1097` records fastest lap 104 at **141.662 s**.
- `data/raw/wec_2025_spa_race/laps_81.json:1790-1791` records lap 106 at **141.623 s**, driven by Charlie Eastwood, with `GF`, no pit crossing and no pit-time marker.
- The app includes lap 106 as clean, so the pace table's `best_s` is **0.039 s faster** than the source classification's fastest-lap value. The included-lap median remains internally reproducible; that does not prove sporting validity of the included laps.
- No other LMGT3 classification-fastest-versus-raw-minimum discrepancy was found in the executed comparison. #33's fastest lap agrees.

The existing quality table has no check for this discrepancy: it contains **40 information records** for unexplained slow laps, **one warning** for unreliable pit time, and **zero errors**. A zero error count therefore must not be read as certification of complete sporting validity.

**Required manual evidence:** Reconcile #81 lap 104 and lap 106 against authoritative event timing/lap analysis and any applicable lap-deletion or penalty decisions. Do not infer that lap 106 was deleted, that the source classification is wrong, or that a clean flag proves a valid competitive lap. Decide the accepted Phase 1 labeling/data limitation after that reconciliation. No data was corrected during this review.

## Dashboard behavior and acceptance limits

Default selections are both Corvettes. The driver table has six rows, stints 21 rows and pit entries 19 rows. Individual #33 and #81 selections show respectively **3/10/9** and **3/11/10** driver/stint/pit rows. Rival #21 shows **3/11/10**. The pace table and box plot intentionally remain class-wide with 18 cars; selection highlights cars rather than narrowing that comparison. Data-quality tables also remain event-wide. This is consistent with the current code (`app.py:78-85`, `:109-123`), but the sidebar's general `Cars` label may suggest a global filter; accept or clarify that behavior during manual UAT.

The empty-selection path displays `Pick at least one car.` without an exception. Both lap-chart zoom states execute. The default chart titles distinguish lap times, clean-lap pace, driver pace, pit-to-pit stints and estimated pit-entry time loss. Trace inspection verifies class-wide median ordering and the stated focus coloring. These are programmatic checks of chart data/configuration, not pixel-level visual approval.

Temporary copies of the existing real raw dataset were used for missing-file scenarios. Only those copies were modified and published to temporary output directories; original raw/processed data and `CURRENT` were left intact.

Before/after aggregate SHA-256 checks matched for all 65 existing dataset files and 19 source/test/config/dependency files, confirming preservation during the review.

## Assumptions and unsupported interpretations

- **Clean is an analytical filter, not an official valid-lap decision.** A green flag at the line cannot establish that the whole lap was green, free of slow zones, traffic, penalties or lap deletion. The 105% cutoff is an explicit heuristic.
- **Caution labels are coarse.** `Other` is not unambiguously Safety Car and may include the chequered crossing. Stored race-control periods are OpenWEC-derived majority flags indexed by lap number, not authoritative messages aligned to each GT3 car. No official caution-duration validation was performed.
- **Pit estimates are not stationary service times.** In-lap plus out-lap minus twice the car's median clean time combines transit, service and pace effects. Caution and consecutive entries make estimates incomparable; drive-throughs and service stops cannot be distinguished. `pit_time_s` appears truncated and is not used as measured duration.
- **Stints are pit-to-pit segments.** They are not verified fuel stints, tyre sets, or regulatory driver-time segments. Source stint agreement is not independent physical telemetry validation.
- **Pace ranking is conditional.** No correction is made for driver class, Balance of Performance, fuel, track evolution or traffic. Driver/stint trends are not isolated tyre degradation.
- **Missing data is bounded.** Missing/empty/damaged files are visibly reported; previously documented malformed-only response and unobserved in-lap limitations remain outside this dataset's successful checks. Do not generalize this UAT to every possible future response.
- **Time-zone semantics are not reconciled.** Raw crossing times and elapsed parsing agree internally; no official time-zone conversion accuracy was established.

## Signoff recommendation

**NEEDS_MANUAL_VERIFICATION** — the existing dataset's core functional calculations are reproducible. Before unconditional Phase 1 signoff, resolve or formally accept the #81 fastest-lap discrepancy and visually review all six tabs, filtering expectations, chart legibility and null-data/unknown-status displays in a working browser.

Official FIA/ACO accuracy remains NOT_VERIFIED. No new application High-severity regression was demonstrated by these checks; UAT-11 is an observed disagreement between saved source records, not an application defect. No Phase 2 work was performed.

## Manual UAT (to be filled in by the reviewer)

Run `uv run streamlit run app.py`, open http://localhost:8501 and check each tab in a browser.
Status: PASS / FAIL / ACCEPTED_LIMITATION. Note anything confusing, unreadable or wrong.

| ID | Tab | What to check | Status | Notes |
|---|---|---|---|---|
| MUAT-01 | Lap times | Lap types readable (pit, caution, slow marked); zoom works; car switch works | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-02 | Pace comparison | 18 cars ordered by median; Corvettes highlighted; you can explain why #33 finished ahead of #81 despite slower median | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-03 | Drivers | Driver names correct per car; pace table matches the box plot | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-04 | Stints | Stint boundaries make sense against pit entries; driver per stint correct | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-05 | Pit entries | Pit-loss chart readable; caution / back-to-back entries clearly marked | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-06 | Data quality | Lap-type counts and issues list readable; no unexplained errors | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-07 | Sidebar | Clear that pace and quality tabs stay class-wide while others follow car selection | PASS | Manual browser review by owner, 2026-11-05 |
| MUAT-08 | #81 fastest lap (UAT-11) | Reconciled with official timing, or formally accepted as an unverified source limitation | ACCEPTED_LIMITATION | Unverified source inconsistency (0.039 s); does not affect median pace or ranks |

## Sign-off

| Item | Value |
|---|---|
| Reviewer | Project owner |
| Date | 2026-11-05 |
| Decision | APPROVED_WITH_LIMITATIONS |
| Release | v0.1.0 |
