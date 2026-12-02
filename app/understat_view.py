"""Season overview, fixtures and comparisons using the same Understat dataset."""

from html import escape
from itertools import accumulate

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from football_intelligence.analytics import match_rows, season_label, summary
from football_intelligence.espn_data import logo_url
from football_intelligence.understat_data import xA_label
from charts import finish, form_chart, goals_chart, points_chart, BLUE, TEAL, GOLD
from metric_labels import TEAM_LABELS
from league_view import render_league
from squad_view import render_player_trends, render_players


def fmt(value, decimals=0):
    return "—" if value is None or pd.isna(value) else f"{value:,.{decimals}f}"


LOGO_COLUMN = st.column_config.ImageColumn(" ", width="small")  # Crest beside the club name, no header text.


def highlight_brighton(frame):
    """Standings with Brighton's row highlighted and decimals limited to two digits."""
    return frame.style.apply(lambda row: ["background-color: #e3efff; color: #123456; font-weight: bold"
                                          if "Brighton" in str(row["Team"]) else ""] * len(row), axis=1).format(precision=2)


def two_decimals(frame):
    """Show decimal columns with two digits; integer columns (points, matches) stay whole numbers."""
    return {c: st.column_config.NumberColumn(format="%.2f") for c in frame.columns
            if pd.api.types.is_float_dtype(frame[c])}


def without_empty_columns(frame):
    """Drop columns a source does not publish (every value missing); return the frame and their labels."""
    empty = [c for c in frame.columns if frame[c].isna().all()]
    return frame.drop(columns=empty), empty


def paired_chart(categories, actual, expected, names=("Actual", "Expected")):
    fig = go.Figure()
    fig.add_bar(x=categories, y=actual, name=names[0], marker_color=BLUE)
    fig.add_bar(x=categories, y=expected, name=names[1], marker_color=TEAL)
    return finish(fig)


def last_five_card(matches):
    """Return the form card markup, ordered from the oldest result to the latest."""
    labels = {"W": "Win", "D": "Draw", "L": "Loss"}
    badges = "".join(
        f'<span class="form-badge form-badge-{escape(match["result"])}" '
        f'title="{labels.get(match["result"], "Result")}" '
        f'aria-label="{labels.get(match["result"], "Result")}">{escape(match["result"])}</span>'
        for match in matches[-5:]
    )
    return stat_card("Last 5", f'<div class="form-sequence">{badges}</div>', "Oldest to latest")


def stat_card(label, body, sub):
    """One card layout (label, fixed-height body, detail line) so cards in a row share their size."""
    return (f'<div class="stat-card"><div class="label">{escape(label)}</div>{body}'
            f'<div class="sub" title="{escape(sub)}">{escape(sub)}</div></div>')


def value_line(text):
    # Long club names are cut with an ellipsis; the full text stays in the tooltip.
    return f'<div class="value" title="{escape(text)}">{escape(text)}</div>'


def match_day(row):
    return row["date"].strftime("%a %d/%m/%Y") if row["date"] else "Date to be confirmed"


def render_comparison(source):
    result = source.comparison()
    if result.error:
        st.warning(result.error)
    if not result.data or not result.data.get("rows"):
        st.info("No season comparisons are available.")
        return
    rows = result.data["rows"]
    seasons = [row["season"] for row in rows]
    chosen = st.multiselect("Seasons to compare", seasons, default=seasons, format_func=season_label)
    rows = [r for r in rows if r["season"] in chosen]
    for note in result.data.get("notes", []):
        st.caption(note)
    if not rows:
        st.info("Select at least one season to compare.")
        return
    labels = [season_label(r["season"]) for r in rows]
    fig = go.Figure()
    fig.add_bar(x=labels, y=[r.get("xG") for r in rows], name="Team xG", marker_color=BLUE)
    # Hatching marks partial xA only; a season whose source publishes no xA has no bar at all.
    fig.add_bar(x=labels, y=[r.get("xA") for r in rows], name="Player xA (hatched = partial)", marker_color=TEAL,
                marker_pattern_shape=["/" if r.get("xA_available", True) and not r["xA_complete"] else "" for r in rows],
                customdata=["Not published for this season" if not r.get("xA_available", True)
                            else "Complete player rows" if r["xA_complete"]
                            else "Partial: multi-club or missing values excluded" for r in rows],
                hovertemplate="%{x}<br>xA: %{y:.2f}<br>%{customdata}<extra></extra>")
    st.plotly_chart(finish(fig, 360, "Season total"), width="stretch", key="season_xg_xa")
    st.caption("Team xG comes from standings. xA sums Brighton-only player rows; hatched bars are partial and exclude combined transfer rows. Current-season totals cover only matches played so far.")
    models = sorted({r.get("xg_model", "Understat") for r in rows})
    if len(models) > 1:
        st.caption("xG model: " + ", ".join(f"{m} for {', '.join(season_label(r['season']) for r in rows if r.get('xg_model', 'Understat') == m)}"
                                            for m in models)
                   + ". The models differ, so compare xG, xGA and expected points within the same model.")
    left, right = st.columns(2)
    left.plotly_chart(paired_chart(labels, [r.get("goals") for r in rows], [r.get("xG") for r in rows], ("Goals", "xG")),
                      width="stretch", key="season_goals_xg")
    right.plotly_chart(paired_chart(labels, [r.get("points") for r in rows], [r.get("xPTS") for r in rows], ("Points", "Expected points")),
                       width="stretch", key="season_points_xpts")
    comparison = pd.DataFrame(rows).rename(columns={**TEAM_LABELS, "season": "Season", "xA_complete": "xA complete",
                                                   "xA_available": "xA available", "xg_model": "xG model",
                                                   "excluded_multi_club": "Multi-club rows excluded", "source": "Source", "stale": "Stale snapshot"})
    comparison["Season"] = comparison["Season"].map(season_label)
    if "Played" in comparison:
        comparison["xG / match"] = comparison["xG"] / comparison["Played"].replace(0, float("nan"))
        comparison["xA / match"] = comparison["xA"] / comparison["Played"].replace(0, float("nan"))
    st.dataframe(comparison, hide_index=True, width="stretch", column_config=two_decimals(comparison))
    st.download_button("Download season comparison · CSV", comparison.to_csv(index=False).encode("utf-8-sig"),
                       file_name="brighton-season-comparison.csv", mime="text/csv")


def render_dashboard(source, season, dataset):
    data = dataset.data or {"players": [], "standings": [], "matches": [], "totals": {}, "notes": []}
    team, totals = data.get("team") or {}, data.get("totals", {})
    if dataset.error:
        st.warning(dataset.error + (" Showing the last saved snapshot." if dataset.stale else ""))
    for note in data.get("notes", []):
        st.caption(note)
    if data.get("source"):
        stamp = "CSV file modified" if data["source"] == "Understat CSV" else "Snapshot retrieved"
        st.caption(f"{data['source']} · {stamp} (UTC): {dataset.fetched_at or 'not available'}")
    # Results come from the most recent source (ESPN when the Understat snapshot is behind).
    record = data.get("record") or team
    metrics = st.columns(5)
    played = record.get("matches")
    for col, label, value in zip(metrics, ["Points earned", "Position", "Points / match", "Goals for", "Goals against"],
                               [fmt(record.get("points")), fmt(record.get("number")),
                                fmt(record.get("points") / played, 2) if played and record.get("points") is not None else "—",
                                fmt(record.get("goals")), fmt(record.get("ga"))]):
        col.metric(label, value)
    metrics = st.columns(4)
    for col, label, value in zip(metrics, ["Expected goals · xG", "Expected goals against · xGA", "Expected points", xA_label(totals)],
                               [team.get("xG"), team.get("xGA"), team.get("xPTS"), totals.get("xA")]):
        col.metric(label, fmt(value, 2))
    if record.get("source") == "ESPN":
        st.caption(f"Points, position and goals: ESPN after {fmt(played)} matches. "
                   f"Expected metrics: {data.get('source')} after {fmt(team.get('matches'))} matches; ESPN has no xG data.")
    rows = []
    if data.get("match_details_available"):
        try:
            rows = match_rows(data, team_id=data["brighton_team_id"])
        except (ValueError, KeyError, TypeError):
            st.warning("Inconsistent match data: match charts are unavailable.")
    completed = [row for row in rows if row["played"]]
    overview, matches_tab, standings_tab, league_tab, compare, players_tab = st.tabs(
        ["Overview", "Matches", "Standings", "League context", "Season comparison", "Players"])
    with overview:
        st.subheader("The season at a glance")
        st.caption(f"{fmt(played)} matches played · {fmt(record.get('wins'))} wins · {fmt(record.get('draws'))} draws · {fmt(record.get('loses'))} defeats")
        left, right = st.columns(2)
        with left, st.container(border=True):
            st.subheader("Goals and expected goals")
            st.plotly_chart(paired_chart(["Scored", "Conceded"], [team.get("goals"), team.get("ga")],
                                         [team.get("xG"), team.get("xGA")], ("Goals", "Expected goals")), width="stretch", key="overview_xg")
        with right, st.container(border=True):
            st.subheader("Points and expected points")
            st.plotly_chart(paired_chart([season_label(season)], [team.get("points")], [team.get("xPTS")],
                                         ("Points", "Expected points")), width="stretch", key="overview_xpts")
        if completed:
            last = completed[-1]
            upcoming = [r for r in rows if not r["played"] and r["status"] == "SCHEDULED"]
            a, b, c = st.columns(3)
            a.markdown(stat_card("Latest result", value_line(f"{last['gf']}–{last['ga']}"),
                                 f"vs {last['opponent']} · {last['venue']} · {match_day(last)}"), unsafe_allow_html=True)
            b.markdown(last_five_card(completed), unsafe_allow_html=True)
            nxt = upcoming[0] if upcoming else None
            c.markdown(stat_card("Next opponent", value_line(nxt["opponent"] if nxt else "—"),
                                 f"{match_day(nxt)} · {nxt['venue']}" if nxt else "No fixture scheduled"),
                       unsafe_allow_html=True)
            left, right = st.columns(2)
            left.plotly_chart(points_chart({season_label(season): rows}), width="stretch", key="points")
            right.plotly_chart(goals_chart(rows), width="stretch", key="goals")
            left.plotly_chart(form_chart(rows), width="stretch", key="form")
            if all(r["xg"] is not None and r["xga"] is not None for r in completed):
                games = [r["game"] for r in completed]
                fig = go.Figure()
                fig.add_scatter(x=games, y=list(accumulate(r["xg"] for r in completed)), name="Cumulative xG",
                                mode="lines+markers", line_color=BLUE)
                fig.add_scatter(x=games, y=list(accumulate(r["xga"] for r in completed)), name="Cumulative xGA",
                                mode="lines+markers", line_color=GOLD)
                right.plotly_chart(finish(fig, 300, "Expected goals"), width="stretch", key="match_xg")
        elif not data.get("match_details_available"):
            st.info("The historical CSVs contain season totals, not individual matches. For this season's fixtures, "
                    "match xG and match pages, run scripts/fetch_history.py (Understat archive).")
        st.subheader("All team statistics")
        if team:
            team_table, empty = without_empty_columns(pd.DataFrame([team]).rename(columns=TEAM_LABELS))
            st.dataframe(team_table, hide_index=True, width="stretch", column_config=two_decimals(team_table))
            if empty:
                st.caption("Not available for this season: " + ", ".join(empty) + ".")
        with st.expander("Advanced team metrics"):
            st.markdown("**NPxG / NPxGA:** expected goals for/against excluding penalties. **NPxGD:** their difference. "
                        "**PPDA:** opposition passes per defensive action; lower values indicate more intense pressing. "
                        "**PPDA allowed:** the opposing teams' pressing measure. **Deep completions:** passes completed close to goal. "
                        "**xPTS:** expected points from the chance-quality model. Team xG is kept separate from the sum of player xG in the supplied files. "
                        "Seasons up to 2025/26 use Understat's xG model; from 2026/27 the values come from Sportmonks (via xGTables), "
                        "which does not publish the non-penalty, PPDA and deep-completion fields.")
    with matches_tab:
        st.subheader("Albion's fixtures")
        if not rows:
            st.info("No match-level data is available for this season. Its season totals and player statistics remain available in the other tabs.")
        else:
            st.markdown("**Home and away**")
            split = []
            for side in ("Home", "Away"):
                s = summary([r for r in rows if r["venue"] == side])
                per_match = (lambda v: v / s["played"] if v is not None and s["played"] else None)
                split.append({"Venue": side, "Played": s["played"], "W": s["wins"], "D": s["draws"], "L": s["losses"],
                              "Points": s["points"], "Points / match": s["ppg"], "GF": s["gf"], "GA": s["ga"],
                              "xG / match": per_match(s["xg"]), "xGA / match": per_match(s["xga"]),
                              "Clean sheets": s["clean_sheets"]})
            st.dataframe(pd.DataFrame(split), hide_index=True, width="stretch",
                         column_config={c: st.column_config.NumberColumn(format="%.2f")
                                        for c in ("Points / match", "xG / match", "xGA / match")})
            st.caption("Finished matches only. xG and xGA are from Brighton's perspective.")
            a, b = st.columns(2)
            venue = a.selectbox("Venue", ["All", "Home", "Away"])
            phase = b.selectbox("Matches", ["All", "Finished", "Upcoming"])
            filtered = [r for r in rows if (venue == "All" or venue == r["venue"])
                        and (phase == "All" or r["played"] == (phase == "Finished"))]
            frame = pd.DataFrame([{"Date": r["date"].strftime("%d/%m/%Y") if r["date"] else None,
                                   # Understat ids carry no crest; fall back to the name matched to saved ESPN clubs.
                                   "Logo": logo_url(r.get("opponent_id")) or (data.get("logos") or {}).get(r["opponent"]),
                                   "Opponent": r["opponent"], "Venue": r["venue"],
                                   "BHA score": f"{r['gf']}–{r['ga']}" if r["played"] else None,
                                   "xG": r["xg"], "xGA": r["xga"],
                                   "Result": r["result"], "Points": r["points"],
                                   "Status": ("Finished" if r["played"] else "In play" if r["status"] == "IN_PLAY"
                                              else "Postponed" if r["status"] == "POSTPONED" else "Scheduled"),
                                   # Relative link: opens this app's match page in a new browser tab.
                                   "Details": f"?match={r['id']}" if r["played"] and str(r["id"]).startswith(("espn:", "understat:")) else None}
                                  for r in filtered])
            config = {c: st.column_config.NumberColumn(format="%.2f") for c in ("xG", "xGA")}
            config["Details"] = st.column_config.LinkColumn("Details", display_text="Open ↗",
                                                            help="Open the full match page in a new tab")
            config["Logo"] = LOGO_COLUMN
            st.dataframe(frame, hide_index=True, width="stretch", column_config=config)
            if not filtered:
                st.info("No matches match the filters.")
            elif not frame["Details"].notna().any():
                st.caption("Match pages need a download: scripts/fetch_matches.py for the current season (ESPN), "
                           "scripts/fetch_history.py for past seasons (Understat archive).")
            st.download_button("Download filtered matches · CSV",
                               frame.drop(columns=["Logo", "Details"], errors="ignore").to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"brighton-{season}-matches.csv", mime="text/csv")
    with standings_tab:
        st.subheader(f"Premier League · {season_label(season)}")
        table = data.get("standings", [])
        latest = data.get("league_table")
        if latest:
            # The live snapshot is behind: show ESPN's current table, keep the source's advanced one below.
            frame = pd.DataFrame(latest)
            frame.insert(frame.columns.get_loc("team"), "Logo", frame.pop("team_id").map(logo_url))
            frame = frame.rename(columns=TEAM_LABELS)
            frame.insert(frame.columns.get_loc("GA") + 1, "GD", frame["GF"] - frame["GA"])
            st.dataframe(highlight_brighton(frame), hide_index=True, width="stretch", height=740,
                         column_config={"Logo": LOGO_COLUMN})
            st.caption(f"ESPN table after {fmt(record.get('matches'))} Brighton matches, saved "
                       f"{str(record.get('fetched_at'))[:10]}. ESPN has no expected-goals metrics.")
            st.download_button("Download standings · CSV", frame.drop(columns="Logo").to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"premier-league-{season}-standings.csv", mime="text/csv")
        if not table:
            if not latest:
                st.info("No standings are available for this season.")
        else:
            frame, empty = without_empty_columns(pd.DataFrame(table).rename(columns=TEAM_LABELS))
            # Source rows carry names only; crests come from the ESPN clubs saved for the season.
            frame.insert(frame.columns.get_loc("Team"), "Logo", frame["Team"].map((data.get("logos") or {}).get))
            container = (st.expander(f"Advanced metrics · {data.get('source')} after {fmt(team.get('matches'))} matches")
                         if latest else st.container())
            with container:
                st.dataframe(highlight_brighton(frame), hide_index=True, width="stretch", height=740,
                             column_config={"Logo": LOGO_COLUMN})
                if empty:
                    st.caption("Not available for this season: " + ", ".join(empty) + ".")
                st.download_button("Download advanced standings · CSV" if latest else "Download standings · CSV",
                                   frame.drop(columns="Logo").to_csv(index=False).encode("utf-8-sig"),
                                   file_name=f"premier-league-{season}-{'advanced-' if latest else ''}standings.csv",
                                   mime="text/csv")
    with league_tab:
        render_league(data, season)
    with compare:
        st.subheader("Brighton through the seasons")
        render_comparison(source)
        st.divider()
        render_player_trends(source)
    with players_tab:
        render_players(data, season)
