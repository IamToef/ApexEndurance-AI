# ApexEndurance AI

[![CI](https://github.com/IamToef/ApexEndurance-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/IamToef/ApexEndurance-AI/actions/workflows/ci.yml)

Turns public FIA WEC (World Endurance Championship) timing data into validated Parquet tables, a
Streamlit dashboard, a leakage-checked ML dataset and a next-lap-time model benchmark.

- **Ingest and validate** race data from the [OpenWEC API](https://api.openwec.com/docs): raw
  JSON kept as received, self-checks against the source, a quality log.
- **Explore** a race in the dashboard: lap times, pace comparison, drivers, stints, pit entries,
  data quality. First case study: WEC 2025 6 Hours of Spa-Francorchamps, LMGT3 class, focused on
  the TF Sport Corvettes (found from the classification, not hard-coded).
- **Predict** the next lap time at the moment a car finishes the previous lap, assuming the next
  lap is a normal green-flag lap, and compare the model with simple guesses.

## Dashboard

Lap times of one car, coloured by lap type (WEC 2025 Spa, #33 TF Sport Corvette):

![Lap times tab: scatter of car #33 lap times by lap number, marked as green, in, out, caution and start laps](docs/images/lap_times.png)

Clean-lap pace of every LMGT3 car, focus cars in blue:

![Pace comparison tab: box plot of clean-lap times per LMGT3 car, with the two TF Sport Corvettes highlighted](docs/images/pace_comparison.png)

## Results

**The model did not beat the baselines under the rule set in advance.**

Mean absolute error in seconds per lap (lower is better), LMGT3 class:

| Method | Spa 2024 (1,449 laps) | Imola 2025 (2,696 laps) |
|---|---|---|
| Baseline: median of last 5 green laps | 2.860 | 1.013 |
| Baseline: median of green laps in the current stint | 2.754 | 1.012 |
| Huber regression | 3.271 | 1.148 |
| Histogram gradient boosting (selected) | 2.765 | 0.989 |

Spa 2024 is predicted from a model trained on Imola 2024; Imola 2025 from Imola 2024 + Spa 2024.
Gradient boosting is slightly ahead of the 5-lap median on both, but slightly behind the stint
median on Spa 2024, and on Imola 2025 the 95% intervals of its gain over both baselines include
zero. A win required all four comparisons to be better with intervals above zero.

Why the negative result can be trusted:

- Candidates, hyperparameters, inputs and the selection and win rules were fixed before any model
  result was seen, and were not tuned afterwards.
- The final test race (Spa 2025) is still locked: no model has been scored on it.
- Leakage is tested: features for lap *n* come only from laps up to *n−1*, and changing the
  outcome columns of the scored rows does not change the predictions.

Measured on Python 3.11 with scikit-learn 1.9.1. Intervals, method and diagnosis:
[docs/benchmark.md](docs/benchmark.md) (Vietnamese); raw numbers:
[phase_2_2_metrics.json](docs/results/phase_2_2_metrics.json).

## Limitations

- Only two races were scored. The intervals reflect differences between cars within a race, not
  between races, and may be too narrow.
- The same two folds were used to select the model and to report it, so the numbers are slightly
  optimistic.
- The data has no fuel load, tyre information, weather or traffic. Lap-time trends are not a
  measure of tyre wear.
- Predictions cover normal green laps only, not pit or caution laps. This is not a race strategy
  tool.
- Spa 2025 was explored in the dashboard work; "locked" refers to model training, selection and
  scoring.
- No hosted demo. The model is not part of the dashboard.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.11 if needed.

```bash
git clone https://github.com/IamToef/ApexEndurance-AI.git
cd ApexEndurance-AI
uv sync
```

### API key (optional)

Everything the pipeline uses is public: results, race-control, and **per-car** laps
(`/sessions/{id}/laps/{car}`). A key only raises the rate limit. To use one, copy
`.env.example` to `.env` (git-ignored) and fill in the key:

```
OPENWEC_API_KEY=owec_...
```

A shell variable (`$env:OPENWEC_API_KEY = "owec_..."` in PowerShell) takes priority over `.env`.
Request keys at <https://openwec.com/api-keys>. The SDK sends the key as the `X-API-Key`
header; it is never written to logs, raw files or the manifest. The ingest log shows
`API key configured: True/False` so you can confirm it was picked up.

## Run

### Dashboard

```bash
# Fetch raw data + build normalized Parquet (~45 s, 40 requests, no key needed)
uv run python scripts/ingest.py wec_2025_spa_race

uv run streamlit run app.py          # http://localhost:8501
```

Re-running is safe: files already fetched are skipped. Add `--offline` to rebuild Parquet from
raw files only, or `--refresh` to re-fetch everything.

### ML dataset and model

The dataset needs all four events in [configs/ml_dataset.yaml](configs/ml_dataset.yaml): Imola
2024 and Spa 2024 (train), Imola 2025 (validation), Spa 2025 (test).

```bash
uv run python scripts/ingest.py wec_2024_imola_race wec_2024_spa_race wec_2025_imola_race wec_2025_spa_race --skip-existing
uv run python scripts/build_ml_dataset.py     # -> data/ml/v2/{samples.parquet,manifest.json,splits.json}
uv run python scripts/evaluate_model.py       # prints the tables, rewrites the metrics JSON
```

The default evaluation does not load the test race. Its one-time final run is behind
`--run-final-test`. The printed conclusion is in Vietnamese: `Không thắng mốc` means "did not
beat the baseline". The published numbers used a dataset with `content_sha256` starting
`38fa721a`; a different hash (for example after the source data changes) can give different
numbers.

`uv run python scripts/discover_events.py` lists WEC race sessions (read-only).

## Test

```bash
uv run pytest          # synthetic data and a mocked API, no network
uv run ruff check .
```

## Add another event or car

Add an entry to [configs/events.yaml](configs/events.yaml). Names are matched against the API
(case-insensitive, exact then substring); `focus` fields are substring rules on the results.

```yaml
wec_2025_le_mans_race:
  series: WEC
  year: 2025
  event: LE MANS
  session: Race
  classes: [LMGT3]
  focus: {team: TF Sport, vehicle: Corvette}
```

Then `uv run python scripts/ingest.py wec_2025_le_mans_race`. The dashboard's event selector
lists every processed event.

## Layout

```
configs/events.yaml                     event + focus-car rules
configs/ml_dataset.yaml                 train / validation / test events
scripts/ingest.py                       fetch -> normalize -> Parquet
scripts/build_ml_dataset.py             processed tables -> ML dataset
scripts/evaluate_model.py               models vs baselines -> metrics JSON
src/apex/ingestion/openwec_source.py    SDK calls, retries, raw store + manifest
src/apex/processing/normalize.py        validation, time parsing, lap classification, quality log
src/apex/analytics/metrics.py           pace, drivers, stints, pit entries, consistency
src/apex/visualization/charts.py        Plotly figures
src/apex/ml/                            dataset.py, build.py, model.py
app.py                                  Streamlit dashboard
tests/                                  unit + integration tests
data/                                   raw, processed and ML data (git-ignored)
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md): design, source findings, limitations.
- [Data dictionary](docs/DATA_DICTIONARY.md), [ML data dictionary](docs/ML_DATA_DICTIONARY.md),
  [ML data availability](docs/ML_DATA_AVAILABILITY.md).
- Background (Vietnamese): [project overview](docs/01_PROJECT_OVERVIEW.md),
  [Phase 1 summary](docs/02_PHASE_1_SUMMARY.md), [racing knowledge](docs/03_KNOWLEDGE.md).

## Data source and licence

Data: OpenWEC API, which republishes Al Kamel Systems public timing exports. OpenWEC is not
affiliated with the ACO, FIA or any racing organization, and neither is this project. Raw and
processed data are not committed; regenerate them with the commands above.

Code: [MIT License](LICENSE). The licence covers the code, not the timing data.
