"""Single-match page in the style of a live-score app: score, timeline, statistics and lineups on a pitch."""

from datetime import datetime
from html import escape
import math
import re
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from football_intelligence.espn_data import BRIGHTON_ID, logo_url
from football_intelligence.xgtables_data import HISTORY_BRIGHTON_ID

ROME = ZoneInfo("Europe/Rome")
BRIGHTON_COLOR, OTHER_COLOR = "#1475E1", "#A9B6C8"  # Colour follows the club, home or away.
# Shot map: two categorical hues, validated with the dataviz palette checks (contrast relieved by labels and a table).
SHOT_COLORS = {"brighton": "#1475E1", "other": "#C98A1A"}
PITCH_LINE = "#C9D3E0"
EVENT_LABELS = {"goal": ("⚽", "Goal"), "penalty_goal": ("⚽", "Penalty goal"), "own_goal": ("⚽", "Own goal"),
                "penalty_missed": ("✖", "Penalty missed"), "yellow_card": ("🟨", "Yellow card"),
                "red_card": ("🟥", "Red card"), "substitution": ("⇄", "Substitution")}
KEY_STATS = ("expectedGoals", "possessionPct", "totalShots", "shotsOnTarget", "wonCorners", "foulsCommitted", "yellowCards")
SHOT_RESULTS = {"Goal": "Goal", "SavedShot": "Saved", "MissedShots": "Missed", "BlockedShot": "Blocked",
                "ShotOnPost": "Hit the post"}
# ESPN position codes name formation slots, so the same code can sit in different lines
# (LM is a holding midfielder in a 4-2-3-1 and a wing-back in a 3-4-2-1). Depth only orders
# players from goal to attack; the formation string decides where each line ends.
# Observed in saved matches: SW is the screen in front of a back three (3-1-4-2) and M a striker
# slot in a 4-3-1-2, so they sit between those lines rather than where their names suggest.
DEPTH = {"G": 0, "GK": 0, "CD": 1, "CB": 1, "LB": 1, "RB": 1, "LCB": 1, "RCB": 1, "LWB": 1.5, "RWB": 1.5,
         "SW": 1.8, "DM": 2, "CM": 3, "LCM": 3, "RCM": 3, "LM": 3, "RM": 3, "AM": 4, "LW": 4, "RW": 4,
         "CF": 4.5, "LCF": 4.5, "RCF": 4.5, "M": 4.5, "F": 5, "LF": 5, "RF": 5, "ST": 5}


def fmt(value, percent=False):
    if value is None:
        return "—"
    return f"{value:g}%" if percent else f"{value:g}"


def is_brighton(team):
    return team.get("id") in (BRIGHTON_ID, HISTORY_BRIGHTON_ID)


def colors(match):
    return {side: BRIGHTON_COLOR if is_brighton(match[side]) else OTHER_COLOR for side in ("home", "away")}


def depth(player):
    return DEPTH.get((player.get("position") or "").split("-")[0], 3)


def side(player):
    """-2 wide left … +2 wide right, from the player's own point of view."""
    code = player.get("position") or ""
    if code.endswith("-L") or code in ("LCB", "LCM", "LCF"):
        return -1
    if code.endswith("-R") or code in ("RCB", "RCM", "RCF"):
        return 1
    return -2 if code[:1] == "L" else 2 if code[:1] == "R" else 0


def formation_lines(starters, formation):
    """Goalkeeper first, then each line from defence to attack, every line ordered left to right."""
    keepers = [p for p in starters if depth(p) == 0]
    outfield = sorted((p for p in starters if depth(p) != 0), key=depth)  # Stable: ties keep ESPN's order.
    counts = [int(n) for n in formation.split("-")] if formation and re.fullmatch(r"\d(-\d){1,5}", formation) else []
    lines = []
    if counts and sum(counts) == len(outfield):
        start = 0
        for count in counts:
            lines.append(outfield[start:start + count])
            start += count
    else:  # Unknown or inconsistent formation: one line per depth level.
        for player in outfield:
            if lines and depth(lines[-1][0]) == depth(player):
                lines[-1].append(player)
            else:
                lines.append([player])
    return [line for line in [keepers] + [sorted(line, key=side) for line in lines] if line]


PARTICLES = {"van", "von", "de", "der", "den", "da", "di", "dos", "das", "del", "la", "le", "ten", "ter"}


def short_name(name):
    parts = (name or "").split()
    if len(parts) < 2:
        return name or ""
    # Keep surname particles: "Jan Paul van Hecke" -> "van Hecke", "Maxim De Cuyper" -> "De Cuyper".
    tail = [parts[-1]]
    for word in reversed(parts[1:-1]):
        if word.lower() not in PARTICLES:
            break
        tail.insert(0, word)
    return " ".join(tail)


def marks(player):
    items = []
    goals = int(player.get("goals") or 0)
    if goals:
        items.append("⚽" if goals == 1 else f"⚽×{goals}")
    if player.get("own_goals"):
        items.append("⚽ OG")
    if player.get("red"):
        items.append("🟥")
    elif player.get("yellow"):
        items.append("🟨")
    if player.get("subbed_out"):
        items.append(f"↓{player.get('sub_minute') or ''}")
    return " ".join(items)


def shirt(player, color):
    text = "white" if color == BRIGHTON_COLOR else "#102F55"
    return f'<span class="shirt" style="background:{color};color:{text}">{escape(str(player.get("jersey") or ""))}</span>'


def pitch(match):
    """Both teams on one vertical pitch: home in the lower half attacking up, away mirrored above."""
    palette = colors(match)
    players = []
    for side_name, top, bottom in (("home", 94, 58), ("away", 6, 42)):
        lineup = match.get("lineups", {}).get(side_name) or {}
        lines = formation_lines([p for p in lineup.get("players", []) if p["starter"]], lineup.get("formation"))
        for row, line in enumerate(lines):
            y = top + (bottom - top) * row / max(len(lines) - 1, 1)
            for column, player in enumerate(line):
                x = 100 * (column + 1) / (len(line) + 1)
                x = x if side_name == "home" else 100 - x  # The away team faces the other way.
                title = " · ".join(str(part) for part in (
                    player.get("name"), f"#{player['jersey']}" if player.get("jersey") else None,
                    player.get("understat_position") or player.get("position"),
                    f"xG {player['xg']:.2f}" if player.get("xg") is not None else None) if part)
                players.append(f'<div class="pl" style="left:{x:.1f}%;top:{y:.1f}%" title="{escape(title)}">'
                               f'{shirt(player, palette[side_name])}<span class="pname">{escape(short_name(player.get("name")))}</span>'
                               f'<span class="pmarks">{escape(marks(player))}</span></div>')
    label = lambda side_name, cls: (f'<div class="pitch-team {cls}">{escape(match[side_name]["name"])} · '
                                    f'{escape((match.get("lineups", {}).get(side_name) or {}).get("formation") or "formation n/a")}</div>')
    return (f'<div class="pitch-wrap">{label("away", "top")}<div class="pitch"><div class="halfway"></div>'
            '<div class="circle"></div><div class="box top"></div><div class="box bottom"></div>'
            '<div class="six top"></div><div class="six bottom"></div>'
            f'{"".join(players)}</div>{label("home", "bottom")}</div>')


def bench(match, side_name):
    palette = colors(match)
    lineup = match.get("lineups", {}).get(side_name) or {}
    subs = [p for p in lineup.get("players", []) if not p["starter"]]
    rows = []
    for player in sorted(subs, key=lambda p: not p["subbed_in"]):
        change = (f'↑ {player.get("sub_minute") or ""} for {player.get("replaced") or "?"}' if player["subbed_in"]
                  else "Unused")
        rows.append(f'<div class="bench-row">{shirt(player, palette[side_name])}<div><b>{escape(player.get("name") or "")}</b>'
                    f' <span class="pmarks">{escape(marks(player))}</span><br><span>{escape(change)}</span></div></div>')
    return (f'<div class="bench"><div class="bench-title">{escape(match[side_name]["name"])} · substitutes</div>'
            + ("".join(rows) or '<div class="bench-row"><span>Not available</span></div>') + "</div>")


def crest(team):
    # Decorative: the club name sits next to it, so the alt text is empty.
    url = logo_url(team.get("id")) or team.get("logo")  # Understat pages carry a crest matched by name.
    return f'<img class="crest-badge" src="{escape(url)}" alt="">' if url else ""


def scoreboard(match):
    home, away = match["home"], match["away"]
    finished = match["status"] == "FINISHED"
    score = f"{home['score']} – {away['score']}" if finished else "vs"
    halftime = (f"Half time {home['halftime']} – {away['halftime']}"
                if finished and home["halftime"] is not None and away["halftime"] is not None else
                "Full time" if finished else "Not played yet")
    when = datetime.fromisoformat(match["date"])
    # Understat dates have no kickoff time: show the day only, never an invented 00:00.
    kickoff = (when.strftime("%a %d/%m/%Y") if match.get("date_precision") == "day"
               else when.astimezone(ROME).strftime("%a %d/%m/%Y · %H:%M (Rome)"))
    details = [kickoff, match.get("venue"), f"Referee: {match['referee']}" if match.get("referee") else None,
               f"Attendance: {match['attendance']:,}" if match.get("attendance") else None]
    return (f'<div class="scoreboard"><div class="season">{escape(match.get("season_name") or "Premier League")}</div>'
            f'<div class="teams"><div class="team home">{escape(home["name"])}{crest(home)}</div>'
            f'<div class="score">{escape(score)}</div>'
            f'<div class="team away">{crest(away)}{escape(away["name"])}</div></div><div class="halftime">{escape(halftime)}</div>'
            f'<div class="meta">{" · ".join(escape(str(d)) for d in details if d)}</div></div>')


def timeline(match):
    rows = []
    for event in sorted(match.get("events", []), key=lambda e: e.get("seconds") or 0):
        icon, label = EVENT_LABELS.get(event["kind"], ("•", event["kind"]))
        if event["kind"] == "substitution":
            who = f'<b>{escape(event["player"] or "")}</b> on<br><span>{escape(event["other"] or "")} off</span>'
        else:
            assist = f'<br><span>Assist: {escape(event["other"])}</span>' if event["kind"] == "goal" and event["other"] else ""
            who = f'<b>{escape(event["player"] or "")}</b>{assist}'
        cell = (f'<span class="icon" role="img" aria-label="{label}" title="{label}">{icon}</span>'
                f'<div><div class="kind">{label}</div>{who}</div>')
        home_cell, away_cell = (cell, "") if event["side"] == "home" else ("", cell)
        rows.append(f'<div class="tl-row"><div class="tl-side home">{home_cell}</div>'
                    f'<div class="tl-minute">{escape(event.get("minute") or "")}</div>'
                    f'<div class="tl-side away">{away_cell}</div></div>')
    return '<div class="timeline">' + "".join(rows) + "</div>" if rows else ""


def stat_bars(match, keys=None):
    palette = colors(match)
    stats = [s for s in match.get("stats", []) if (keys is None or s["key"] in keys)
             and (s["home"] is not None or s["away"] is not None)]
    if keys:
        stats.sort(key=lambda s: keys.index(s["key"]))
    rows = []
    for s in stats:
        home, away = s["home"] or 0, s["away"] or 0
        share = 50 if home + away == 0 else 100 * home / (home + away)
        label = s["label"].capitalize() if s["label"].isupper() else s["label"]
        rows.append(f'<div class="stat-row"><div class="stat-values"><b>{fmt(s["home"], s["percent"])}</b>'
                    f'<span>{escape(label)}</span><b>{fmt(s["away"], s["percent"])}</b></div><div class="stat-bar">'
                    f'<div style="width:{share:.1f}%;background:{palette["home"]}"></div>'
                    f'<div style="width:{100 - share:.1f}%;background:{palette["away"]}"></div></div></div>')
    return '<div class="stat-list">' + "".join(rows) + "</div>"


def shot_map(match):
    """Every shot on one horizontal pitch (105 × 68 m): home attacks right, away left. Size follows xG;
    a filled marker is a goal, a ring any other outcome. Own goals are not the scorer's shots and are left out."""
    fig = go.Figure()
    line = dict(color=PITCH_LINE, width=1)
    for x0, y0, x1, y1 in ((0, 0, 105, 68), (0, 13.84, 16.5, 54.16), (88.5, 13.84, 105, 54.16),
                           (0, 24.84, 5.5, 43.16), (99.5, 24.84, 105, 43.16)):
        fig.add_shape(type="rect", x0=x0, y0=y0, x1=x1, y1=y1, line=line, layer="below")
    fig.add_shape(type="line", x0=52.5, y0=0, x1=52.5, y1=68, line=line, layer="below")
    fig.add_shape(type="circle", x0=52.5 - 9.15, y0=34 - 9.15, x1=52.5 + 9.15, y1=34 + 9.15, line=line, layer="below")
    for side_name in ("home", "away"):
        team = match[side_name]
        color = SHOT_COLORS["brighton" if is_brighton(team) else "other"]
        shots = [s for s in match.get("shots", []) if s["side"] == side_name and s["result"] != "OwnGoal"]
        for goal in (True, False):
            rows = [s for s in shots if (s["result"] == "Goal") == goal]
            if not rows:
                continue
            # Understat coordinates run 0–1 towards the opponent's goal; the away side is mirrored.
            xs = [s["x"] * 105 if side_name == "home" else (1 - s["x"]) * 105 for s in rows]
            ys = [s["y"] * 68 if side_name == "home" else (1 - s["y"]) * 68 for s in rows]
            fig.add_scatter(
                x=xs, y=ys, mode="markers", name=f"{team['name']} · {'goals' if goal else 'other shots'}",
                legendgroup=side_name,
                marker=dict(size=[8 + 34 * math.sqrt(s["xg"]) for s in rows], color=color if goal else "rgba(0,0,0,0)",
                            symbol="circle", line=dict(color="white" if goal else color, width=2)),
                customdata=[[s["player"], s["minute"], s["xg"], SHOT_RESULTS.get(s["result"], s["result"]),
                             s.get("situation") or "—", s.get("assisted_by") or "—"] for s in rows],
                hovertemplate="%{customdata[0]} · %{customdata[1]}'<br>xG %{customdata[2]:.2f} · %{customdata[3]}"
                              "<br>%{customdata[4]} · assist: %{customdata[5]}<extra></extra>")
    # Direct labels say who attacks which way, so identity never rests on colour alone.
    for side_name, x, anchor, arrow in (("home", 103, "right", "→"), ("away", 2, "left", "←")):
        fig.add_annotation(x=x, y=71, text=f"{escape(match[side_name]['name'])} attacks {arrow}", showarrow=False,
                           xanchor=anchor, font=dict(color="#102F55", size=12))
    fig.update_layout(height=440, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="white", hovermode="closest",
                      margin=dict(l=8, r=8, t=56, b=8), font=dict(family="Arial", color="#102F55"),
                      legend=dict(orientation="h", y=1.18, x=0))
    fig.update_xaxes(range=[-2, 107], visible=False)
    fig.update_yaxes(range=[-2, 73], visible=False, scaleanchor="x", scaleratio=1)
    return fig


def shot_table(match):
    """The shot map as a table: the accessible, sortable view of the same shots."""
    names = {side_name: match[side_name]["name"] for side_name in ("home", "away")}
    return pd.DataFrame([{"Minute": s["minute"], "Team": names[s["side"]], "Player": s["player"], "xG": s["xg"],
                          "Outcome": "Own goal" if s["result"] == "OwnGoal" else SHOT_RESULTS.get(s["result"], s["result"]),
                          "Situation": s.get("situation"), "Body part": s.get("shot_type"), "Assist": s.get("assisted_by")}
                         for s in sorted(match.get("shots", []), key=lambda s: s["minute"])])


def render_match_page(source, match_id):
    st.markdown('<a class="back-link" href="./" target="_self">← Back to the dashboard</a>', unsafe_allow_html=True)
    result = source.match(match_id)
    if result.data is None:
        st.error(result.error or "This match is not available.")
        return
    match = result.data
    source_name = match.get("source", "ESPN")
    understat = source_name != "ESPN"
    st.markdown(scoreboard(match), unsafe_allow_html=True)
    has_shots = bool(match.get("shots"))
    tabs = st.tabs(["Summary", "Statistics", "Lineups"] + (["Shots"] if has_shots else []))
    summary, statistics, lineups = tabs[:3]
    with summary:
        events = timeline(match)
        left, right = st.columns([3, 2])
        with left:
            st.subheader("Key moments")
            if match.get("events_origin") == "shots":
                st.caption("The archive has no event list for this match: goals come from its shots, "
                           "substitution minutes are estimated from minutes played and cards are not available.")
            if events:
                st.markdown(events, unsafe_allow_html=True)
            else:
                st.info("No goals, cards or substitutions are recorded for this match.")
        with right:
            st.subheader("At a glance")
            st.markdown(stat_bars(match, KEY_STATS), unsafe_allow_html=True)
    with statistics:
        if match.get("stats"):
            st.markdown(stat_bars(match), unsafe_allow_html=True)
            st.caption(f"Team statistics from {source_name}. Bars show each side's share of the combined value"
                       + (" (for PPDA a lower value means more pressing)." if understat else "."))
        else:
            st.info(f"{source_name} has no team statistics for this match.")
    with lineups:
        if not match.get("lineups"):
            st.info("Lineups are not available for this match.")
        else:
            left, right = st.columns([3, 2])
            left.markdown(pitch(match), unsafe_allow_html=True)
            with right:
                st.markdown(bench(match, "home") + bench(match, "away"), unsafe_allow_html=True)
                st.caption("⚽ goal · 🟨 yellow card · 🟥 red card · ↓ substituted · ↑ came on. "
                           + ("Positions and the formation follow the roles Understat recorded; it lists only the "
                              "substitutes who came on and no shirt numbers. A substitution minute missing from its "
                              "events is estimated from minutes played." if understat
                              else "Positions follow ESPN's formation slots."))
    if has_shots:
        with tabs[3]:
            st.plotly_chart(shot_map(match), width="stretch", key="shot_map")
            st.caption("Marker size follows each shot's xG; filled markers are goals, rings are saved, missed, "
                       "blocked or post. Own goals are not counted as shots. Understat xG model.")
            st.dataframe(shot_table(match), hide_index=True, width="stretch",
                         column_config={"xG": st.column_config.NumberColumn(format="%.2f")})
    st.caption(f"Source: {source_name} · saved {str(result.fetched_at)[:10] if result.fetched_at else 'date not available'}")
