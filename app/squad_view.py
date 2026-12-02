"""Understat Brighton player analysis for the selected season."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from football_intelligence.analytics import season_label
from football_intelligence.understat_data import player_totals, xA_label
from charts import finish, BLUE
from metric_labels import PLAYER_LABELS

# Understat lists every role a player was used in during the season; "S" marks appearances from the bench.
POSITIONS = {"GK": "Goalkeeper", "D": "Defender", "M": "Midfielder", "F": "Forward"}
HIDDEN_TABLE_COLUMNS = ("number", "team", "player_id", "multi_club")  # Still included in the CSV export.


def position_label(code):
    if code is None or pd.isna(code) or not str(code).strip():
        return None
    # Bench appearances are not a role; a player with only "S" has no recorded role and stays blank.
    roles = [POSITIONS.get(part, part) for part in str(code).split() if part != "S"]
    return " / ".join(roles) or None


TREND_METRICS = ("xG90", "xA90", "NPxG90", "xG90xA90", "xGChain90", "xGBuildup90", "min", "goals", "a", "xG", "xA")
COUNT_METRICS = {"min", "goals", "a"}
# One hue, light to dark: magnitude only. The light end stays visibly blue so low values never read as empty cells.
SEQUENTIAL = [[0, "#C6DBF5"], [1, "#0B3F7A"]]


def render_players(data, season):
    st.subheader(f"Brighton players · {season_label(season)}")
    players = data.get("players", [])
    if not players:
        st.info("No Brighton player statistics are available for this season.")
        return
    frame = pd.DataFrame(players)
    totals = player_totals(players)
    metrics = st.columns(4)
    for col, label, value in zip(metrics, ["Players", "Recorded goals", "Recorded assists", xA_label(totals)],
                               [len(players), totals["goals"], totals["assists"], totals["xA"]]):
        col.metric(label, "—" if value is None else f"{value:.2f}" if label.startswith("xA") else f"{value:g}")
    if totals["excluded_multi_club"]:
        st.warning(f"{totals['excluded_multi_club']} player row(s) combine Brighton with another club. Their statistics are retained and labelled, but excluded from club totals and charts. Brighton-only xA is incomplete for this season.")
    st.caption("Season participants, not the current squad. All supplied CSV fields are available in the table and export. Missing values remain blank.")
    search_col, minute_col = st.columns(2)
    search = search_col.text_input("Find a player", key=f"player_search_{season}")
    minutes = minute_col.number_input("Minimum minutes", min_value=0, max_value=10000, value=0, step=90, key=f"player_minutes_{season}")
    include_transfers = st.checkbox("Include rows covering multiple clubs", value=True, key=f"player_transfers_{season}")
    filtered = frame[frame["player"].str.contains(search, case=False, regex=False, na=False)]
    if minutes:
        filtered = filtered[filtered["min"].ge(minutes)]
    if not include_transfers:
        filtered = filtered[~filtered["multi_club"]]
    if filtered.empty:
        st.info("No players match the filters.")
        return
    chart_frame = filtered[~filtered["multi_club"]]
    left, right = st.columns(2)
    for col, field, title, color in ((left, "xG", "Expected goals leaders", "#1475E1"),
                                     (right, "xA", "Expected assists leaders", "#17A398")):
        if chart_frame[field].notna().any():
            leaders = chart_frame.dropna(subset=[field]).nlargest(10, field)
            fig = px.bar(leaders, x="player", y=field, labels={"player": "Player"}, color_discrete_sequence=[color])
            col.subheader(title)
            col.plotly_chart(finish(fig, 320, field), width="stretch", key=f"player_{field}")
    if not chart_frame.empty:
        scatter = chart_frame.dropna(subset=["xG", "goals", "min"])
        if not scatter.empty:
            st.plotly_chart(finish(px.scatter(scatter, x="xG", y="goals", size="min", hover_name="player",
                                              labels={"goals": "Goals", "min": "Minutes"},
                                              color_discrete_sequence=["#135b9b"]), 340, "Goals"),
                            width="stretch", key="player_finishing")
    st.caption("Player charts follow the filters and use Brighton-only rows. xG and xA are expected goals and expected assists; per-90 values are rates, not totals.")
    table = filtered.copy()
    # Without the club column, rows combining clubs keep their label next to the name.
    table.loc[table["multi_club"], "player"] = table["player"] + " (" + table["team"] + ")"
    if "position" in table:
        table["position"] = table["position"].map(position_label)
        table = table[["player", "position"] + [c for c in table.columns if c not in ("player", "position")]]
    # Fields the season's source does not publish are empty for every player: hide them and say so.
    unavailable = [c for c in frame.columns if c not in HIDDEN_TABLE_COLUMNS and frame[c].isna().all()]
    table = table.drop(columns=[c for c in HIDDEN_TABLE_COLUMNS + tuple(unavailable) if c in table]).rename(columns=PLAYER_LABELS)
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={label: st.column_config.NumberColumn(format="%.2f") for field, label in PLAYER_LABELS.items()
                                if field.startswith("x") or field.startswith("NPx")})
    if unavailable:
        st.caption("Not available for this season: " + ", ".join(PLAYER_LABELS.get(c, c) for c in unavailable) + ".")
    st.download_button("Download filtered players · CSV", filtered.rename(columns=PLAYER_LABELS).to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"brighton-{season}-players.csv", mime="text/csv")
    indices = filtered.index.tolist()
    selected = st.selectbox("Player profile", indices, format_func=lambda i: frame.loc[i, "player"], key=f"player_profile_{season}")
    player = frame.loc[selected]
    with st.container(border=True):
        st.subheader(player["player"])
        st.caption(f"{player['team']} · {season_label(season)}")
        if player["multi_club"]:
            st.warning("This row contains combined statistics for all listed clubs. A Brighton-only split is not available in this file.")
        fields = [field for field in frame.columns if field not in ("player", "team", "multi_club", *unavailable)]
        st.dataframe(pd.DataFrame({"Metric": [PLAYER_LABELS.get(f, f) for f in fields],
                                  "Value": ["—" if pd.isna(player[f]) else position_label(player[f]) if f == "position"
                                            else f"{player[f]:.2f}" if isinstance(player[f], float)
                                            else str(player[f]) for f in fields]}), hide_index=True, width="stretch")
    with st.expander("Metric guide"):
        st.markdown("**xG / xA:** expected goals and expected assists. **NPxG / NPG:** expected goals and goals excluding penalties. "
                    "**xGChain:** xG of possessions a player participates in. **xGBuildup:** contribution earlier in those possessions, excluding the final shot and key pass. "
                    "**/ 90:** rate per 90 minutes. Chain and buildup contributions overlap between teammates and should not be summed as team xG. "
                    "**Position:** every role Understat recorded for the player this season (goalkeeper, defender, midfielder, forward). "
                    "It is blank for players with only appearances from the bench, and absent when the season's source does not publish positions. "
                    "**Sources:** Understat for seasons up to 2025/26; Sportmonks via xGTables from 2026/27, which publishes appearances, "
                    "minutes, goals, assists, shots and xG only. Its rows are split by club, so they are always Brighton-only.")


def trend_heatmap(values, minutes, label, decimals):
    fig = go.Figure(go.Heatmap(
        z=values.values, x=[season_label(s) for s in values.columns], y=list(values.index),
        customdata=minutes.values, colorscale=SEQUENTIAL, hoverongaps=False, xgap=2, ygap=2,
        colorbar=dict(title=dict(text=label, side="right"), thickness=12),
        hovertemplate=f"%{{y}} · %{{x}}<br>{label}: %{{z:.{decimals}f}}<br>Minutes: %{{customdata:.0f}}<extra></extra>"))
    finish(fig, 90 + 26 * len(values))
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(type="category", side="top", automargin=True)
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)", automargin=True)
    return fig


def trend_line(history, metric, label, decimals, seasons):
    # Every season stays on the axis: a missing season breaks the line instead of joining its neighbours.
    history = history.set_index("season").reindex(seasons)
    fig = go.Figure(go.Scatter(
        x=[season_label(s) for s in seasons], y=history[metric], mode="lines+markers",
        line=dict(color=BLUE, width=2), marker=dict(size=9, color=BLUE), customdata=history["min"],
        hovertemplate=f"%{{x}}<br>{label}: %{{y:.{decimals}f}}<br>Minutes: %{{customdata:.0f}}<extra></extra>"))
    finish(fig, 300, label)
    fig.update_xaxes(type="category", automargin=True)
    fig.update_yaxes(rangemode="tozero", automargin=True)
    return fig


def render_player_trends(source):
    st.subheader("Players through the seasons")
    result = source.player_history()
    if result.error:
        st.warning(result.error)
    data = result.data or {}
    for note in data.get("notes", []):
        st.caption(note)
    if not data.get("rows"):
        st.info("No player seasons are available.")
        return
    frame = pd.DataFrame(data["rows"])
    left, right = st.columns(2)
    metric = left.selectbox("Metric", TREND_METRICS, format_func=lambda field: PLAYER_LABELS.get(field, field), key="trend_metric")
    minimum = right.number_input("Minimum minutes in a season", min_value=0, max_value=4000, value=450, step=90, key="trend_minutes")
    label, decimals = PLAYER_LABELS.get(metric, metric), 0 if metric in COUNT_METRICS else 2
    qualified = frame[frame["min"].fillna(0).ge(minimum)].dropna(subset=[metric])
    if qualified.duplicated(["player", "season"]).any():
        st.warning("Two Brighton rows share a player name in the same season, so trends cannot link them by name.")
        return
    counts = qualified.groupby("player")["season"].nunique()
    trend = qualified[qualified["player"].isin(counts[counts >= 2].index)]
    if trend.empty:
        st.info("No player reaches the minimum minutes in at least two seasons.")
        return
    totals = trend.groupby("player", as_index=False)["min"].sum()
    order = totals.sort_values(["min", "player"], ascending=[False, True])["player"]
    seasons = sorted(frame["season"].unique())
    values = trend.pivot(index="player", columns="season", values=metric).reindex(index=order, columns=seasons)
    minutes = trend.pivot(index="player", columns="season", values="min").reindex(index=order, columns=seasons)
    st.plotly_chart(trend_heatmap(values, minutes, label, decimals), width="stretch", key="player_trend_heatmap")
    st.caption(f"Players with at least {minimum:,} minutes in two or more seasons, most minutes first. Empty cells: "
               "the player was not at Brighton, played fewer minutes or the value is missing; they are never zero. "
               "Players are linked by name; rows combining clubs are excluded. The current season is partial.")
    if frame.get("xg_model") is not None and frame["xg_model"].nunique() > 1:
        st.caption("From 2026/27 xG comes from Sportmonks instead of Understat: a change in xG across that boundary can "
                   "reflect the model, not only the player. The two sources may also spell a name differently, "
                   "in which case the player is not linked across that boundary.")
    player = st.selectbox("Player trend", list(order), key="trend_player")
    history = trend[trend["player"] == player]
    with st.container(border=True):
        st.subheader(player)
        st.plotly_chart(trend_line(history, metric, label, decimals, seasons), width="stretch", key="player_trend_line")
    table = values.rename(columns=season_label).reset_index().rename(columns={"player": "Player"})
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format=f"%.{decimals}f") for c in table.columns[1:]})
    st.download_button("Download player trends · CSV", table.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"brighton-player-trends-{metric}.csv", mime="text/csv")
