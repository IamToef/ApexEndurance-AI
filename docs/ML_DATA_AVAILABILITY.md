# Data availability and provenance (verified 2026-11-05, updated 2026-12-27)

Checked against the live OpenWEC API (`openwec` SDK 0.3.0, base `https://api.openwec.com/api/v1`),
keyless. Command: `uv run python scripts/discover_events.py --check-laps`.

## Race sessions served

All 16 WEC 2024–2025 race sessions resolve and their classifications list LMGT3 cars.

| Year | Event (event_id → race session_id) | LMGT3 cars in results |
|---|---|---|
| 2024 | Losail 94→662, Imola 95→672, Spa 96→682, São Paulo 98→702, COTA 99→713, Fuji 100→724, Bahrain 101→735 | 18 (São Paulo 17) |
| 2024 | Le Mans 97→692 (also LMP2) | 23 |
| 2025 | Losail 102→752, Imola 103→762, Spa 104→772, São Paulo 106→799, COTA 107→809, Fuji 108→819, Bahrain 109→829 | 18 |
| 2025 | Le Mans 105→789 (also LMP2) | 24 |

Per-car lap data was fetched and verified for 11 of these: the 4 pilot events (see the
implementation report) and, on 2026-12-27, Losail, Le Mans, São Paulo, COTA, Fuji and Bahrain
2024 and Losail 2025. For the other 5 it is expected but **not verified**.

The 7 added races passed every exclusion check of the Phase 2.3 spec: all completed LMGT3 laps
present, at most 0.05% of laps with a quality warning. Table: [benchmark.md](benchmark.md).
Command: `uv run python scripts/check_events.py <event> ...` (read-only, no network).

## Endpoint access (keyless)

| Endpoint | Keyless | Used |
|---|---|---|
| `/series/{s}/seasons/{y}/events`, `.../events/{id}/sessions`, `/events/{id}` | yes | discovery |
| `/sessions/{id}`, `/results`, `/race-control`, `/stints?car=` | yes | Phase 1 tables |
| `/sessions/{id}/laps/{car}` | yes | lap data (one request per car) |
| `/sessions/{id}/gaps` | yes | not used (cumulative times per lap; duplicates rows in the sample seen) |
| `/sessions/{id}/laps` (all cars), `/pace`, `/pit-window` | **no — 401** | not used |

Rate limits are not published; keyless requests share a per-minute budget and 429 carries
`Retry-After` (honoured). The pilot ingestion (3 new events, ~117 requests, ~2.5 min) saw no 429.
Data is Al Kamel public timing republished by OpenWEC; neither is affiliated with this project.
Raw files are kept untouched under `data/raw/` and are not committed.

## Field availability for pace prediction

Labels: **observed** (source value), **derived** (computed here from observed values),
**unavailable**, **ambiguous** (exists but meaning or reliability unclear).

| Need | Status | Source / note |
|---|---|---|
| Event, circuit, session ids | observed | discovery endpoints, `session.json` |
| Session start time | ambiguous | `session_at` labelled UTC but lap clock times look local |
| Car number, class, team, vehicle, tyre supplier | observed | classification |
| Driver identity per lap | observed | `driver_name` on each lap; casing varies between rows |
| Driver id | observed / **unavailable for 2024 Spa** | classification `drivers` list is empty for that event; `driver_key` (normalized name) used instead |
| Lap number, lap time | observed | per-car laps |
| Sector times s1–s3 | observed | equal lap time except on red-flag laps (2024 Spa lap ~88–89, gap ≈ 7 100 s) |
| Speed, top speed | observed | |
| Race elapsed time | observed (string) → derived seconds | |
| Crossing clock time | observed (string) → derived seconds | |
| Pit entry | observed | `crossing_finish_in_pit` |
| Pit exit | derived | lap after an in-lap; `pit_time_s` presence agrees |
| Pit duration | ambiguous | `pit_time_s` whole numbers only, looks truncated |
| Stint position | derived | `lap_in_stint` from observed in-laps |
| Flag at the line | observed | `GF`, `FCY`, `Other` (`Other` also covers the chequered lap) |
| Race-control periods | ambiguous (source-derived) | OpenWEC majority vote over leader lap numbers; not aligned to GT3 laps |
| Final classification | observed, partly unreliable | 2024 Spa `total_time_s` = 357 for the winner: wrong; not used as a feature anyway |
| Red flag | not labelled | visible only as elapsed/sector jumps; flagged by Phase 1 quality checks |
| Fuel, tyre compound/age/temp, telemetry, weather, traffic, penalties, stationary time | **unavailable** | |

## Source quirks found in the pilot

- **#777 (2024 Imola, 2024 Spa):** every lap is served twice with different driver-name casing.
  Phase 1 keeps the first copy and logs `duplicate_lap` (184 and 130 rows). Source stints for this
  car are doubled too (`stint_count_mismatch`).
- **2024 Spa:** no drivers in the classification → `drivers_unavailable`, 53 `driver_unmatched`
  warnings; red flag around lap 88–89 → 14 `elapsed_inconsistent` + 14 `sector_sum_mismatch`.
- **2024 Imola:** 332 laps flagged `slow_unexplained` by the Phase 1 105% rule — far more than other
  events. Consistent with changing conditions (rain was reported at this race), which the data does
  not record. Weather is unavailable, so this cannot be confirmed from the data.
