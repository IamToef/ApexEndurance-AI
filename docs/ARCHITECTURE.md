# Architecture

## Flow

```
configs/events.yaml
        │
        ▼
scripts/ingest.py ──► ingestion/openwec_source.py ──► data/raw/<event>/*.json + manifest.json
        │                (openwec SDK: resolve ids;                (exact API responses)
        │                 raw GETs with retries)
        ▼
processing/normalize.py ──► data/processed/<event>/gen-*/*.parquet  (CURRENT → live gen)
   validate → classify laps → cross-checks → quality log
        │
        ▼
app.py (Streamlit) ── DuckDB reads Parquet ── analytics/metrics.py ── visualization/charts.py

data/processed/<event>/ (the events in configs/ml_dataset.yaml)
        │
        ├──► scripts/check_events.py   (read-only quality checks before a race is added)
        │
        ▼
scripts/build_ml_dataset.py ──► ml/dataset.py + ml/build.py ──► data/ml/<version>/
        │
        ▼
scripts/evaluate_model.py ──► ml/model.py ──► docs/results/phase_2_3_metrics.json
```

Each layer only reads the layer before it from disk, so processing can be re-run offline
(`--offline`) and the dashboard never touches the network.

## Design decisions

- **Raw first.** The SDK's `Session.results()` flattens the nested driver list, so ingestion
  calls the SDK's own HTTP helper (`openwec.client._get`) to keep the exact JSON. That helper is
  private, so the SDK is pinned (`openwec==0.3.0` in `uv.lock`). Session resolution
  (series/year/event/session → id) uses the public `openwec.Session`.
- **Idempotent ingestion.** One file per endpoint; data and `manifest.json` are both written
  atomically (temp file + rename). A cached file is reused only if its manifest entry has the
  same endpoint/params and its bytes match the recorded sha256; anything else is re-fetched.
  `manifest._state` binds the directory to one resolved session: a different session under the
  same event key is refused unless `--refresh`. A refresh that dies half-way is resumed by the
  next run, and processing refuses raw data until an ingestion completes. An unreadable
  manifest is moved aside and everything re-fetched. Nothing is appended, so retries can't
  duplicate records.
- **All-or-nothing publication.** Parquet is rebuilt from raw every run into a staging
  directory, read back, renamed to `gen-<timestamp>`, and only then made live by atomically
  replacing `CURRENT`. The dashboard resolves one generation per run and loads every table
  from it. A failed build leaves the previous generation live.
- **Retries.** 429 (honours `Retry-After`), 5xx and network errors are retried up to 4 attempts
  with exponential backoff. 401/403/404 fail immediately — retrying won't fix them.
- **Only per-car laps.** `/sessions/{id}/laps/{car}` is public; the all-cars `/laps` needs a key.
  Looping cars in the configured classes keeps the whole pipeline keyless. Spa LMGT3 = 40
  requests in ~45 s; no 429 seen.
- **Focus cars by rule.** `focus: {team: TF Sport, vehicle: Corvette}` is matched against the
  classification. No car numbers in code or config. If nothing matches, the quality log gets an
  `error`.
- **Lap classification from observed fields only.** In-lap = `crossing_finish_in_pit`; out-lap
  = the lap after an in-lap; caution = `flag_at_fl` not `GF`; the lap after a caution is
  excluded too. A long lap with no pit or flag marker stays a green lap, flagged
  `slow_unexplained` and left out of pace metrics. The 1.05 threshold is the one tunable
  assumption (`SLOW_FACTOR` in `normalize.py`).
- **Self-checks against the source.** Elapsed time must grow by each lap time, clock times must
  increase, pit markers must pair up, lap counts must match the classification, and our stint
  split must match OpenWEC's own. At Spa 2025 all of these pass for all 18 LMGT3 cars.
- **Missing data stays visible.** Every car of the configured classes is expected to have
  timing; a missing, damaged or empty lap file is a quality `error` and a dashboard banner. A
  lap after a data gap, or with an unknown pit flag, is `unknown_context` and never a clean lap;
  a stint still splits at an observed in-lap even if the out-lap is missing.
- **Analytics on demand.** Stints, pit entries and pace tables are cheap pandas functions over
  `laps`, so only the normalized tables are stored.

## Next-lap model (Phase 2.2, re-measured in 2.3)

`src/apex/ml/model.py` reads an ML dataset, fits two candidates (`huber`, `hgb`) on each replay
fold and scores them against two baselines: the median of the last 5 green laps (main) and the
median of the current stint's green laps. `scripts/evaluate_model.py` is the CLI around it: it
prints the tables and writes the metrics JSON. Columns are listed in
[ML_DATA_DICTIONARY.md](ML_DATA_DICTIONARY.md), results in [benchmark.md](benchmark.md).

- **Learns the difference from the main baseline**, so circuits with very different lap lengths
  share one target scale.
- **Inputs only from `FEATURE_COLUMNS`.** Identifiers and absolute clock values are left out.
  Preprocessing is fitted on each fold's training rows only.
- **Rules fixed before the result they judge:** candidates, hyperparameters and inputs
  ([2.2 spec](specs/2026-12-27-mo-hinh-du-doan-vong.md)); the added races, exclusion rules and
  conclusion rule ([2.3 spec](specs/2026-12-27-them-chang-dua-do-lai-mo-hinh.md), both
  Vietnamese). `hgb` was selected in 2.2 and is not re-selected.
- **Verdict on unseen races only.** Imola 2024, Spa 2024 and Imola 2025 were looked at in 2.2:
  still scored and reported, never part of the conclusion. A dataset with no other scored race
  is refused.
- **Dataset v3:** 11 races, 9 replay folds, 6 of them judging. Phase 2.3 did not beat the
  baselines under the rule (11 of 12 comparisons better).
- **Re-running 2.2:** the current code produces the 2.3 numbers; use commit `03c92be` for 2.2.
- **Test event locked.** By default its rows are never loaded. `--run-final-test` scores it once
  and is refused if the results directory holds any `*final_test*.json` file.
- **Refuses a dataset** whose column names or order, or manifest feature list, differ from the
  code. It does not re-hash values; `build_ml_dataset.py` does that.

No model file or per-lap prediction is saved, and the dashboard does not use the model.

## Phase 1A discovery (verified 2026-11-04 against the live API)

| Item | Finding |
|---|---|
| SDK | `openwec` 0.3.0 on PyPI (MIT). Base URL `https://api.openwec.com/api/v1`. OpenAPI at `https://api.openwec.com/openapi.json` |
| Auth | Optional `X-API-Key` header. Public: series/events/sessions, results, race-control, stints, **per-car laps**. Key required: all-car `/laps`, `/pace` (both return 401 without one) |
| Docs mismatch | SDK README says `.laps()` and `.stints()` need a key; the API serves per-car laps and stints without one (OpenAPI: "Public; a key raises the rate limit") |
| Rate limits | Undocumented numbers. Keyless reads share a per-minute budget; 429 carries `Retry-After`. No rate-limit headers on 200 responses |
| Identifiers | WEC 2025 event `104` = "SPA FRANCORCHAMPS" (round 3); session `772` = "Race" (`session_at` 2025-05-10 14:00) |
| Corvettes | From the classification: **#33** (Keating / Edgar / Juncadella) and **#81** (Van Rompuy / Andrade / Eastwood), team "TF Sport", vehicle "Corvette Z06 LMGT3.R". Overall P27 and P28, both 136 laps |
| Lap fields | See the data dictionary. Per-lap driver, sectors, speed, pit-lane crossing, flag at the line, elapsed and clock time |
| Not available | Fuel, tyre compound/age/temperature, telemetry, stationary pit time, official race-control messages, penalties, driver-change times, weather, class position, gaps for lapped cars |

### Ambiguous fields

- `pit_time_s`: whole numbers only (0, 1, 2, 11). The 11 sits on a 935 s lap of car #59 (a
  long garage stop), so it looks like truncated minutes. Not used as a duration.
- `flag_at_fl = "Other"`: OpenWEC labels it "Safety Car", but it also marks the chequered lap
  (car #81 lap 136, 142 s). Treated as "not green", nothing more.
- `race-control` periods are majority-vote flags by leader lap number; they don't map to GT3
  lap numbers.
- `session_at` says UTC, but clock times start 14:00 — the timezone is unclear.
- Sector sums equal lap time exactly on every lap, so the source may compute one from the
  other; we can't check them independently.

## What the Spa 2025 data shows (examples, not conclusions)

Clean-lap medians in LMGT3: #81 143.34 s (14th of 18), #33 143.48 s (16th of 18), class best
#21 141.73 s. In #81, Eastwood's clean-lap median (142.50 s) beats Andrade (143.45 s) and Van
Rompuy (144.09 s). These comparisons don't control for Balance of Performance, traffic, fuel
load, tyre age, track evolution or when in the race each driver drove.

## Known limitations

1. The 1.05 × median slow-lap threshold is an assumption; real slow zones or local yellows that
   end green at the line are only caught if slow enough. 40 laps flagged at Spa; 31 of them fall in
   two windows of race time (~70–90 min and ~320–350 min), which suggests field-wide events the
   data doesn't name.
2. Pit-loss estimates mix lane time, stationary time and in/out-lap pace; penalties look like
   stops.
3. Driver comparisons inside a car are confounded by stint timing (fuel, track, traffic).
4. Only the configured classes get lap data. Cross-class comparisons need `classes` widened.
5. The ingestion relies on the SDK's private `_get`; an SDK upgrade could break it (pinned).
6. Tests use synthetic data and a mocked API; live ingestion was verified manually, not in CI.
7. The dashboard was verified by running it headlessly (Streamlit `AppTest`, real Spa data,
   including car changes); visual layout was not reviewed by eye.

## Next steps

- Add a gap-to-class-leader chart from `race_elapsed_s` (data already there).
- Detect field-wide slow zones by aligning laps on `time_of_day_s` instead of lap number.
- Pull Al Kamel's own race-control / classification PDFs if a reliable source appears, to
  separate penalties and get stationary times.
- Add cross-event views via DuckDB. Races after 2025-05-10 stay out of training, so they remain
  available as later test events.
- Add a scheduled live smoke test (one public request) separate from the unit suite.
