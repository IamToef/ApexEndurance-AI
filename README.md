# ApexEndurance AI — Phase 1: Motorsport Data Foundation

Retrieves, validates, stores and visualizes endurance-racing timing data from the
[OpenWEC API](https://api.openwec.com/docs). First case study: **FIA WEC 2025, 6 Hours of
Spa-Francorchamps, Race, LMGT3**, focused on the TF Sport Corvette Z06 LMGT3.R entries
(#33 and #81, discovered from the classification, not hard-coded).

No AI agents, LLMs, strategy optimization or prediction in this phase.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.11 if needed.

```bash
git clone <repo> && cd ApexEndurance-AI
uv sync
```

### API key (optional)

Everything Phase 1 uses is public: results, race-control, and **per-car** laps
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

```bash
# 1. Fetch raw data + build normalized Parquet (~45 s, 40 requests, no key needed)
uv run python scripts/ingest.py wec_2025_spa_race

#    Re-run safely: files already fetched are skipped. Other modes:
uv run python scripts/ingest.py wec_2025_spa_race --offline   # rebuild Parquet from raw only
uv run python scripts/ingest.py wec_2025_spa_race --refresh   # re-fetch everything

# 2. Dashboard (http://localhost:8501)
uv run streamlit run app.py

# 3. Tests (no network) and lint
uv run pytest
uv run ruff check .
```

## Phase 2.1 — ML dataset (no model training)

```bash
uv run python scripts/discover_events.py                     # list WEC race sessions (read-only)
uv run python scripts/ingest.py wec_2024_imola_race wec_2024_spa_race wec_2025_imola_race --skip-existing
uv run python scripts/build_ml_dataset.py                    # -> data/ml/v1/{samples.parquet,manifest.json,splits.json}
```

Events and their train/validation/test split are in [configs/ml_dataset.yaml](configs/ml_dataset.yaml).
See [docs/PHASE_2_1_IMPLEMENTATION_REPORT.md](docs/PHASE_2_1_IMPLEMENTATION_REPORT.md),
[docs/ML_DATA_DICTIONARY.md](docs/ML_DATA_DICTIONARY.md) and
[docs/ML_DATA_AVAILABILITY.md](docs/ML_DATA_AVAILABILITY.md).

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
configs/events.yaml               event + focus-car rules
scripts/ingest.py                 CLI: fetch -> normalize -> parquet
src/apex/ingestion/openwec_source.py   SDK calls, retries, raw store + manifest
src/apex/processing/normalize.py       validation, time parsing, lap classification, quality log
src/apex/analytics/metrics.py          pace, drivers, stints, pit entries, consistency
src/apex/visualization/charts.py       Plotly figures
app.py                            Streamlit dashboard
tests/                            unit + mocked-API integration tests (synthetic data)
data/raw/<event>/                 untouched API JSON + manifest.json   (git-ignored)
data/processed/<event>/gen-*/     normalized Parquet, one dir per build; CURRENT names the live one
```

Why this project, what Phase 1 delivers, and background knowledge (Vietnamese):
[docs/01_PROJECT_OVERVIEW.md](docs/01_PROJECT_OVERVIEW.md),
[docs/02_PHASE_1_SUMMARY.md](docs/02_PHASE_1_SUMMARY.md),
[docs/03_KNOWLEDGE.md](docs/03_KNOWLEDGE.md).

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (design, source findings, limitations,
next steps) and [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md).

## Data source and licence

Data: OpenWEC API, which republishes Al Kamel Systems public timing exports. OpenWEC is not
affiliated with the ACO, FIA or any racing organization, and neither is this project. Raw and
processed data are not committed; regenerate them with the commands above.
