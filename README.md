# ApexEndurance AI

[![CI](https://github.com/IamToef/ApexEndurance-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/IamToef/ApexEndurance-AI/actions/workflows/ci.yml)

Turns public FIA WEC (World Endurance Championship) timing data into validated Parquet tables, a
Streamlit dashboard, a leakage-checked ML dataset and a next-lap-time model benchmark.

A fan project: I like the Corvette GT3, and wanted to see how far public data can go in
answering the questions a race engineer cares about.

- **Ingest and validate** race data from the [OpenWEC API](https://api.openwec.com/docs): raw
  JSON kept as received, self-checks against the source, a quality log.
- **Explore** a race in the dashboard: lap times, pace comparison, drivers, stints, pit entries,
  data quality. First case study: WEC 2025 6 Hours of Spa-Francorchamps, LMGT3 class, focused on
  the TF Sport Corvettes (found from the classification, not hard-coded).
- **Predict** the next lap time at the moment a car finishes the previous lap, assuming the next
  lap is a normal green-flag lap, and compare the model with simple guesses.

Want to try it? See [How to run](#how-to-run).

## Dashboard

Lap times of one car, coloured by lap type (WEC 2025 Spa, #33 TF Sport Corvette):

![Lap times tab: scatter of car #33 lap times by lap number, marked as green, in, out, caution and start laps](docs/images/lap_times.png)

Clean-lap pace of every LMGT3 car, focus cars in blue:

![Pace comparison tab: box plot of clean-lap times per LMGT3 car, with the two TF Sport Corvettes highlighted](docs/images/pace_comparison.png)

## Results

**The model did not beat the baselines under the rule set in advance.** A win required it to be
better than both baselines on all six judging races. It was better in **11 of 12** comparisons,
beat both baselines on **5 of 6** races, and lost to the stint baseline at Le Mans.

Mean absolute error in seconds per lap (lower is better), LMGT3 class. The model is histogram
gradient boosting; each race is predicted from a model trained only on earlier races.

| Race (laps scored) | Median of last 5 green laps | Median of current stint | Model |
|---|---|---|---|
| Le Mans 2024 (3,469) | 11.254 | **10.293** | 10.604 |
| São Paulo 2024 (3,053) | 0.672 | 0.774 | **0.583** |
| COTA 2024 (2,351) | 1.192 | 1.203 | **1.123** |
| Fuji 2024 (2,781) | 1.354 | 1.380 | **1.274** |
| Bahrain 2024 (3,001) | 1.887 | 2.262 | **1.699** |
| Losail 2025 (3,387) | 1.424 | 1.471 | **1.342** |

Averaged over the six races, the model's error is 0.923 of the 5-lap baseline's and 0.884 of the
stint baseline's. This was also fixed in advance as a side number that cannot change the verdict.

Why the result can be trusted:

- The model, its inputs and settings, the win rule and the rules for excluding a race were fixed
  before the six judging races were scored.
- Races already looked at in the previous round (Imola 2024, Spa 2024, Imola 2025) are reported
  but do not count towards the verdict.
- The final test race (Spa 2025) is still locked: no model has been scored on it.
- Leakage is tested: features for lap *n* come only from laps up to *n−1*, and changing the
  outcome columns of the scored rows does not change the predictions.

Dataset v3: 38,195 rows from 11 races. Measured on Python 3.11 with scikit-learn 1.9.1.
Intervals, method and diagnosis: [docs/benchmark.md](docs/benchmark.md) (Vietnamese); raw numbers:
[phase_2_3_metrics.json](docs/results/phase_2_3_metrics.json).

## Limitations

- The verdict rests on six races. The intervals reflect differences between cars within a race,
  not between races, and may be too narrow.
- Errors at Le Mans are far larger than at the other races, for the baselines too.
- The data has no fuel load, tyre information, weather or traffic. Lap-time trends are not a
  measure of tyre wear.
- Predictions cover normal green laps only, not pit or caution laps. This is not a race strategy
  tool.
- Spa 2025 was explored in the dashboard work; "locked" refers to model training, selection and
  scoring.
- No hosted demo. The model is not part of the dashboard.

## How to run

You need [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
No API key is needed, and uv installs Python 3.11 if it is missing.

### 1. Install

```bash
git clone https://github.com/IamToef/ApexEndurance-AI.git
cd ApexEndurance-AI
uv sync
```

### 2. Download one race

The repo contains no race data, so this step is required before opening the dashboard.

```bash
uv run python scripts/ingest.py wec_2025_spa_race     # ~45 s, 40 requests
```

### 3. Open the dashboard

```bash
uv run streamlit run app.py
```

Open <http://localhost:8501> and pick a race under **Event** in the sidebar. Press `Ctrl+C` in the
terminal to stop it.

If the page says "No processed data", step 2 has not finished. If port 8501 is busy, add
`--server.port 8502`. Re-running step 2 is safe: files already fetched are skipped. Add
`--offline` to rebuild Parquet from raw files only, or `--refresh` to re-fetch everything.

### 4. Reproduce the model results (optional)

The dataset needs all eleven races in [configs/ml_dataset.yaml](configs/ml_dataset.yaml): nine for
training (Losail 2024 to Losail 2025), Imola 2025 (validation) and Spa 2025 (test).

```bash
uv run python scripts/ingest.py wec_2024_losail_race wec_2024_imola_race wec_2024_spa_race wec_2024_le_mans_race wec_2024_sao_paulo_race wec_2024_cota_race wec_2024_fuji_race wec_2024_bahrain_race wec_2025_losail_race wec_2025_imola_race wec_2025_spa_race --skip-existing
uv run python scripts/build_ml_dataset.py     # -> data/ml/v3/{samples.parquet,manifest.json,splits.json}
uv run python scripts/evaluate_model.py       # prints the tables, rewrites the metrics JSON
```

The default evaluation does not load the test race. Its one-time final run is behind
`--run-final-test`. The printed conclusion is in Vietnamese: `Không thắng mốc` means "did not
beat the baseline". The published numbers used a dataset with `content_sha256` starting
`b1240b00`; a different hash (for example after the source data changes) can give different
numbers, and the last digits may differ on another machine.

`uv run python scripts/check_events.py <event> ...` prints the data-quality checks used to accept
a new race (read-only). `uv run python scripts/discover_events.py` lists WEC race sessions.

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
scripts/check_events.py                 data-quality checks for new races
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
