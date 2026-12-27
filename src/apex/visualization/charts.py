"""Plotly figures for the dashboard. Pure functions: DataFrame in, Figure out."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

# Reference categorical order (dataviz skill palette); assigned in fixed order, never cycled.
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
MUTED = "#a3a29c"

LAP_TYPE_STYLE = {  # lap type -> (color, symbol)
    "green": (SERIES[0], "circle"),
    "in_lap": (SERIES[1], "triangle-down"),
    "out_lap": (SERIES[2], "triangle-up"),
    "caution_or_other": (SERIES[3], "square"),
    "after_caution": (SERIES[4], "diamond"),
    "start": (SERIES[6], "star"),
    "unknown_context": (MUTED, "x"),  # pit status unknown or previous lap missing
}


def _layout(fig, title, y="Lap time (s)"):
    fig.update_layout(title=title, yaxis_title=y, legend_title_text="", hovermode="closest",
                      margin={"l": 10, "r": 10, "t": 50, "b": 10})
    return fig


def lap_evolution(laps: pd.DataFrame, car: str, y_max: float | None = None) -> go.Figure:
    """One car's laps, coloured and shaped by observed lap type."""
    d = laps[laps.car_number == car]
    fig = go.Figure()
    for t, (color, symbol) in LAP_TYPE_STYLE.items():
        g = d[d.lap_type == t]
        if g.empty:
            continue
        slow = g.is_slow_unexplained
        fig.add_scatter(
            x=g.lap_number, y=g.lap_time_s, mode="markers", name=t.replace("_", " "),
            marker={"color": color, "symbol": symbol, "size": 8,
                        "line": {"width": [2 if s else 0 for s in slow], "color": "#0b0b0b"}},
            customdata=g[["driver_name", "flag_at_fl", "stint_number"]],
            hovertemplate="Lap %{x}<br>%{y:.3f}s<br>%{customdata[0]}<br>"
                          "flag %{customdata[1]} · stint %{customdata[2]}<extra></extra>")
    if y_max:
        fig.update_yaxes(range=[d.lap_time_s.min() - 1, y_max])
    return _layout(fig, f"Car #{car} lap times (outlined = slow, cause not observed)").update_xaxes(
        title="Lap")


def _empty(title: str, message: str, y="Lap time (s)") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, xref="paper", yref="paper", x=0.5, y=0.5)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, title, y)


def pace_box(laps: pd.DataFrame, entries: pd.DataFrame, cars: list[str]) -> go.Figure:
    """Clean-lap distribution per car, sorted by median. Focus cars in blue, others muted."""
    title = "Green-flag clean-lap pace by car (blue = focus cars)"
    d = laps[laps.is_clean_lap.astype(bool) & laps.car_number.isin(cars)].merge(
        entries, on="car_number")
    if d.empty:
        return _empty(title, "No clean laps for the selected cars")
    order = d.groupby("car_number").lap_time_s.median().sort_values().index
    fig = go.Figure()
    for car in order:
        g = d[d.car_number == car]
        focus = bool(g.is_focus.iloc[0])
        fig.add_box(y=g.lap_time_s, name=f"#{car} {g.team.iloc[0]}", boxpoints=False,
                    marker_color=SERIES[0] if focus else MUTED, showlegend=False)
    return _layout(fig, title)


def driver_box(laps: pd.DataFrame, cars: list[str]) -> go.Figure:
    d = laps[laps.is_clean_lap.astype(bool) & laps.car_number.isin(cars)].copy()
    if d.empty:
        return _empty("Clean-lap pace by driver", "No clean laps for the selected cars")
    d["who"] = "#" + d.car_number + " " + d.driver_name.fillna("unknown")
    order = d.groupby("who").lap_time_s.median().sort_values().index.tolist()
    fig = px.box(d, x="who", y="lap_time_s", color="car_number", points=False,
                 category_orders={"who": order}, color_discrete_sequence=SERIES)
    return _layout(fig, "Clean-lap pace by driver").update_xaxes(title="")


def stint_timeline(stints: pd.DataFrame, drivers: pd.DataFrame) -> go.Figure:
    """Pit-to-pit stints per car, coloured by the driver's slot in the entry list."""
    slot = {(r.car_number, r.full_name.casefold()): int(r.slot) for r in drivers.itertuples()}
    fig = go.Figure()
    shown = set()
    for s in stints.itertuples():
        first = s.drivers.split(" / ")[0] if s.drivers else ""
        k = slot.get((s.car_number, " ".join(first.casefold().split())), 0)
        color = SERIES[k - 1] if k else MUTED
        name = f"driver slot {k}" if k else "unknown driver"
        fig.add_bar(
            y=[f"#{s.car_number}"], x=[s.span_laps], base=[s.start_lap - 1], orientation="h",
            marker={"color": color, "line": {"color": "white", "width": 2}},
            name=name, legendgroup=name, showlegend=name not in shown,
            hovertemplate=(f"#{s.car_number} stint {s.stint_number}<br>laps {s.start_lap}-"
                           f"{s.end_lap}<br>{s.drivers}<br>caution laps {s.caution_laps}"
                           f"<br>laps missing from data {s.missing_laps}<extra></extra>"))
        shown.add(name)
    fig.update_layout(barmode="overlay")
    fig.update_yaxes(type="category")  # Plotly would read "#33" as the number 33
    return _layout(fig, "Stints (pit entry to pit entry)", y="").update_xaxes(title="Lap")


def pit_loss(stops: pd.DataFrame) -> go.Figure:
    """Estimated loss per pit entry. Entries without an estimate (out-lap missing, car never
    returned) are left out of the chart; they stay in the table."""
    title = "Estimated pit-entry time loss (in-lap + out-lap - 2 x median clean lap)"
    d = stops[stops.pit_loss_est_s.notna()].copy()
    if d.empty:
        return _empty(title, "No pit entries with an estimate for the selected cars",
                      "Estimated loss (s)")
    d["condition"] = "green"
    d.loc[d.under_caution.fillna(False).astype(bool), "condition"] = "caution involved"
    d.loc[d.back_to_back.fillna(False).astype(bool), "condition"] = "back-to-back entry"
    # Out-lap pit status unknown: a second entry may be hidden in this estimate.
    d.loc[d.back_to_back.isna(), "condition"] = "out-lap pit status unknown"
    d["driver"] = d.driver_change.map({True: "driver change", False: "same driver"}).fillna(
        "unknown")
    fig = px.scatter(d, x="in_lap", y="pit_loss_est_s", color="condition",
                     symbol="driver", color_discrete_sequence=SERIES,
                     hover_data=["car_number", "driver_in", "driver_out", "in_lap_s", "out_lap_s"])
    fig.update_traces(marker_size=10)
    return _layout(fig, title, y="Estimated loss (s)").update_xaxes(title="In-lap")
