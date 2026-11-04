"""ApexEndurance AI — Phase 1 dashboard.   Run:  uv run streamlit run app.py"""

import duckdb
import pandas as pd
import streamlit as st

from apex.analytics import metrics as m
from apex.config import PROCESSED_DIR
from apex.processing.normalize import published_dir
from apex.visualization import charts

st.set_page_config(page_title="ApexEndurance — Race data", layout="wide")


def generations() -> dict[str, str]:
    """event_key -> published generation directory (only complete generations)."""
    if not PROCESSED_DIR.exists():
        return {}
    gens = {d.name: published_dir(d) for d in PROCESSED_DIR.iterdir() if d.is_dir()}
    return {k: g.as_posix() for k, g in gens.items() if g is not None}


@st.cache_data
def load(gen_dir: str, table: str) -> pd.DataFrame:
    # Keyed by generation path, so a newly published generation is never served stale.
    return duckdb.sql(f"select * from read_parquet('{gen_dir}/{table}.parquet')").df()


gens = generations()
ss = pd.concat([load(g, "session") for g in gens.values()]) if gens else pd.DataFrame()
if ss.empty:
    st.error("No processed data. Run: `uv run python scripts/ingest.py wec_2025_spa_race`")
    st.stop()

# Widgets take display labels (not format_func) so streamlit's AppTest can drive them.
labels = {f"{r.series} {r.year} {r.event} - {r.session_name}": r.event_key for r in ss.itertuples()}
title = st.sidebar.selectbox("Event", list(labels))
event_key = labels[title]
gen = gens[event_key]  # every table below comes from this one generation
laps, entries, drivers, results, quality, rc = (
    load(gen, t) for t in ["laps", "entries", "drivers", "results", "quality", "race_control"])

no_timing = quality[quality.check.isin(["timing_unavailable", "timing_empty"])
                    & quality.severity.eq("error")]
if len(no_timing):
    st.error("Timing data missing for car(s) " + ", ".join("#" + no_timing.car_number) +
             ". They are left out of every chart and table below. See the Data quality tab.")
    st.dataframe(no_timing, hide_index=True)
entries = entries[entries.car_number.isin(laps.car_number)]
if entries.empty:
    st.warning("No car in this event has usable lap data.")
    st.dataframe(quality, hide_index=True)
    st.stop()

car_label = {f"#{r.car_number} {r.team} ({r.vehicle})": r.car_number for r in entries.itertuples()}
focus = [k for k, v in car_label.items() if v in set(entries[entries.is_focus].car_number)]
cars = [car_label[c] for c in st.sidebar.multiselect(
    "Cars", list(car_label), default=focus or list(car_label)[:2])]
st.sidebar.caption("Focus cars are matched from the results by the rules in configs/events.yaml.")
if not cars:
    st.warning("Pick at least one car.")
    st.stop()

st.title(title)
st.caption(
    "Source: OpenWEC API (Al Kamel timing exports). Pace metrics use **clean laps** only: green "
    "flag at the line, not start/in/out lap, not the lap after a caution or a data gap, pit "
    "status known, and not slower than 105% of the car's median green lap (that last rule is "
    "an assumption, its cause is unobserved).")

tabs = st.tabs(["Lap times", "Pace comparison", "Drivers", "Stints", "Pit entries", "Data quality"])

with tabs[0]:
    car = car_label[st.selectbox("Car", [k for k, v in car_label.items() if v in cars])]
    zoom = st.checkbox("Zoom to racing pace (hides long pit/caution laps above 160 s)", value=True)
    st.plotly_chart(charts.lap_evolution(laps, car, 160 if zoom else None), width="stretch")

with tabs[1]:
    st.plotly_chart(charts.pace_box(laps, entries, laps.car_number.unique().tolist()),
                    width="stretch")
    pace = m.car_pace(laps, entries)
    st.dataframe(pace.style.apply(
        lambda r: ["font-weight: bold" if r.car_number in cars else ""] * len(r), axis=1),
        hide_index=True, width="stretch")
    st.caption("Consistency: std_s / iqr_s / cv_pct of clean laps. Ranking does not control for "
               "Balance of Performance, traffic, driver line-up or strategy.")

with tabs[2]:
    st.plotly_chart(charts.driver_box(laps, cars), width="stretch")
    st.dataframe(m.driver_pace(laps[laps.car_number.isin(cars)]), hide_index=True,
                 width="stretch")

with tabs[3]:
    st_df = m.stints(laps[laps.car_number.isin(cars)])
    st.plotly_chart(charts.stint_timeline(st_df, drivers), width="stretch")
    st.dataframe(st_df, hide_index=True, width="stretch")
    st.caption("pace_trend_s_per_lap_uncontrolled is a linear fit of clean-lap time vs lap in "
               "stint. It mixes fuel burn, tyre wear, traffic and track evolution — it is **not** "
               "a tyre-degradation measurement. Fuel use and tyre data are not in the source.")

with tabs[4]:
    stops = m.pit_stops(laps[laps.car_number.isin(cars)])
    st.plotly_chart(charts.pit_loss(stops), width="stretch")
    st.dataframe(stops, hide_index=True, width="stretch")
    st.caption("A pit entry is a lap whose line crossing is in the pit lane (observed). Stationary "
               "time is not available: the source pit_time_s holds whole minutes only. Penalties "
               "(drive-through, stop-and-go) cannot be told apart from service stops.")

with tabs[5]:
    sev = quality.severity.value_counts()
    c = st.columns(4)
    c[0].metric("Laps", len(laps))
    c[1].metric("Errors", int(sev.get("error", 0)))
    c[2].metric("Warnings", int(sev.get("warning", 0)))
    c[3].metric("Info", int(sev.get("info", 0)))
    st.subheader("Lap types per car")
    st.dataframe(m.lap_type_summary(laps), hide_index=True, width="stretch")
    st.subheader("Issues")
    st.dataframe(quality, hide_index=True, width="stretch")
    st.subheader("Source race-control periods")
    st.caption("Derived by OpenWEC from the majority flag per lap number across all classes, so "
               "lap numbers follow the overall leader, not GT3 cars. Shown for reference only.")
    st.dataframe(rc, hide_index=True, width="stretch")
