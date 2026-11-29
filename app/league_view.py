"""Brighton measured against every Premier League team in the selected season."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from football_intelligence.analytics import league_ranks, per_match, season_label
from charts import finish, BLUE, NAVY

OTHER = "#A9B6C8"  # Neutral context colour: only Brighton carries the brand hue.


def ordinal(number):
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def percentile_chart(ranked):
    fig = go.Figure(go.Bar(
        x=[r["percentile"] for r in ranked], y=[r["metric"] for r in ranked], orientation="h",
        marker=dict(color=BLUE, cornerradius=4), showlegend=False,
        text=[f"{ordinal(r['rank'])} of {r['teams']}" for r in ranked], textposition="outside",
        textfont=dict(color=NAVY),
        customdata=[[r["value"], r["league_average"]] for r in ranked],
        hovertemplate="%{y}<br>Brighton: %{customdata[0]:.2f}<br>League average: %{customdata[1]:.2f}"
                      "<br>%{text}<extra></extra>"))
    fig.add_vline(x=50, line_dash="dot", line_color=OTHER, layer="below",
                  annotation_text="Middle of the league", annotation_position="top")
    finish(fig, 70 + 42 * len(ranked))
    fig.update_layout(hovermode="closest", bargap=.35)
    fig.update_xaxes(range=[0, 118], title="Percentile: share of other teams Brighton ranks above",
                     tickvals=[0, 25, 50, 75, 100], automargin=True)
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)", automargin=True)
    return fig


def chance_quality_chart(frame, brighton):
    fig = go.Figure()
    for name, rows, color, size in (("Other teams", frame[frame["team"] != brighton], OTHER, 11),
                                    ("Brighton", frame[frame["team"] == brighton], BLUE, 15)):
        fig.add_scatter(x=rows["xG_pm"], y=rows["xGA_pm"], name=name, mode="markers+text" if name == "Brighton" else "markers",
                        text=rows["team"] if name == "Brighton" else None, textposition="top center",
                        textfont=dict(color=NAVY), customdata=rows["team"],
                        marker=dict(color=color, size=size, line=dict(color="white", width=2)),
                        hovertemplate="%{customdata}<br>xG per match: %{x:.2f}<br>xGA per match: %{y:.2f}<extra></extra>")
    fig.add_vline(x=frame["xG_pm"].mean(), line_dash="dot", line_color=OTHER)
    fig.add_hline(y=frame["xGA_pm"].mean(), line_dash="dot", line_color=OTHER,
                  annotation_text="League average", annotation_position="bottom right")
    finish(fig, 420, "xGA per match (up = fewer conceded)")
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(title="xG per match", automargin=True)
    fig.update_yaxes(autorange="reversed", automargin=True)
    return fig


def luck_chart(frame, brighton):
    frame = frame.sort_values("difference")
    fig = go.Figure()
    for name, rows, color in (("Other teams", frame[frame["team"] != brighton], OTHER),
                              ("Brighton", frame[frame["team"] == brighton], BLUE)):
        fig.add_bar(x=rows["difference"], y=rows["team"], name=name, orientation="h",
                    marker=dict(color=color, cornerradius=4), customdata=rows[["points", "xPTS"]],
                    hovertemplate="%{y}<br>Points: %{customdata[0]}<br>Expected points: %{customdata[1]:.2f}"
                                  "<br>Difference: %{x:+.2f}<extra></extra>")
    fig.add_vline(x=0, line_color=NAVY, line_width=1)
    finish(fig, 60 + 24 * len(frame), None)
    fig.update_layout(barmode="relative", hovermode="closest", bargap=.25)
    fig.update_xaxes(title="Points minus expected points", zeroline=False, automargin=True)
    fig.update_yaxes(categoryorder="array", categoryarray=list(frame["team"]), gridcolor="rgba(0,0,0,0)",
                     automargin=True)
    return fig


def render_league(data, season):
    st.subheader(f"Brighton against the league · {season_label(season)}")
    standings, team = data.get("standings", []), data.get("team")
    if not team or len(standings) < 2:
        st.info("League context needs the full standings for this season, including Brighton.")
        return
    brighton = team["team"]
    st.caption("Values are per match so that teams with different numbers of games remain comparable. "
               "PPDA is a season ratio, not a per-match total.")
    ranks = league_ranks(standings, brighton)
    ranked = [r for r in ranks if r["rank"] is not None]
    if ranked:
        with st.container(border=True):
            st.subheader("Where Brighton rank")
            st.plotly_chart(percentile_chart(ranked), width="stretch", key="league_percentiles")
            st.caption("100 means Brighton rank above every other team; equal values share a rank. "
                       "For xGA, deep completions allowed and PPDA a lower value ranks higher.")
    missing = [r["metric"] for r in ranks if r["rank"] is None]
    if missing:
        st.caption("Not ranked, values missing: " + ", ".join(missing) + ".")
    st.dataframe(pd.DataFrame([{"Metric": r["metric"], "Brighton": r["value"], "League average": r["league_average"],
                                "Rank": f"{ordinal(r['rank'])} of {r['teams']}" if r["rank"] else None,
                                "Percentile": r["percentile"]} for r in ranks]),
                 hide_index=True, width="stretch",
                 column_config={"Brighton": st.column_config.NumberColumn(format="%.2f"),
                                "League average": st.column_config.NumberColumn(format="%.2f"),
                                "Percentile": st.column_config.NumberColumn(format="%.0f")})

    frame = pd.DataFrame([{"team": row["team"], "points": row.get("points"), "xPTS": row.get("xPTS"),
                           "xG_pm": per_match(row, "xG"), "xGA_pm": per_match(row, "xGA")} for row in standings])
    left, right = st.columns(2)
    with left, st.container(border=True):
        st.subheader("Chance quality")
        quality = frame.dropna(subset=["xG_pm", "xGA_pm"])
        if brighton in set(quality["team"]):
            st.plotly_chart(chance_quality_chart(quality, brighton), width="stretch", key="league_xg_xga")
            st.caption("Top right: teams that create more and concede less than the league average.")
        else:
            st.info("xG and xGA are not available for Brighton this season.")
    with right, st.container(border=True):
        st.subheader("Points against expectation")
        luck = frame.dropna(subset=["points", "xPTS"]).assign(difference=lambda f: f["points"] - f["xPTS"])
        if brighton in set(luck["team"]):
            st.plotly_chart(luck_chart(luck, brighton), width="stretch", key="league_luck")
            st.caption("Right of zero: more points than the quality of chances suggests "
                       "(finishing, goalkeeping or fortune). Season totals, not per match.")
        else:
            st.info("Points and expected points are not available for Brighton this season.")
