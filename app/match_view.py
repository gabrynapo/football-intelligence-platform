"""Single-match page in the style of a live-score app: score, timeline, statistics and lineups on a pitch."""

from datetime import datetime
from html import escape
import re
from zoneinfo import ZoneInfo

import streamlit as st

from football_intelligence.espn_data import BRIGHTON_ID, logo_url

ROME = ZoneInfo("Europe/Rome")
BRIGHTON_COLOR, OTHER_COLOR = "#1475E1", "#A9B6C8"  # Colour follows the club, home or away.
EVENT_LABELS = {"goal": ("⚽", "Goal"), "penalty_goal": ("⚽", "Penalty goal"), "own_goal": ("⚽", "Own goal"),
                "penalty_missed": ("✖", "Penalty missed"), "yellow_card": ("🟨", "Yellow card"),
                "red_card": ("🟥", "Red card"), "substitution": ("⇄", "Substitution")}
KEY_STATS = ("possessionPct", "totalShots", "shotsOnTarget", "wonCorners", "foulsCommitted", "yellowCards")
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


def colors(match):
    return {side: BRIGHTON_COLOR if match[side]["id"] == BRIGHTON_ID else OTHER_COLOR for side in ("home", "away")}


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
                title = f"{player.get('name')} · #{player.get('jersey')} · {player.get('position')}"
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
    url = logo_url(team.get("id"))
    return f'<img class="crest-badge" src="{escape(url)}" alt="">' if url else ""


def scoreboard(match):
    home, away = match["home"], match["away"]
    finished = match["status"] == "FINISHED"
    score = f"{home['score']} – {away['score']}" if finished else "vs"
    halftime = (f"Half time {home['halftime']} – {away['halftime']}"
                if finished and home["halftime"] is not None and away["halftime"] is not None else
                "Full time" if finished else "Not played yet")
    kickoff = datetime.fromisoformat(match["date"]).astimezone(ROME).strftime("%a %d/%m/%Y · %H:%M (Rome)")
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


def render_match_page(source, match_id):
    st.markdown('<a class="back-link" href="./" target="_self">← Back to the dashboard</a>', unsafe_allow_html=True)
    result = source.match(match_id)
    if result.data is None:
        st.error(result.error or "This match is not available.")
        return
    match = result.data
    st.markdown(scoreboard(match), unsafe_allow_html=True)
    summary, statistics, lineups = st.tabs(["Summary", "Statistics", "Lineups"])
    with summary:
        events = timeline(match)
        left, right = st.columns([3, 2])
        with left:
            st.subheader("Key moments")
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
            st.caption("Team statistics from ESPN. Bars show each side's share of the combined value.")
        else:
            st.info("ESPN has no team statistics for this match.")
    with lineups:
        if not match.get("lineups"):
            st.info("Lineups are not available for this match.")
        else:
            left, right = st.columns([3, 2])
            left.markdown(pitch(match), unsafe_allow_html=True)
            with right:
                st.markdown(bench(match, "home") + bench(match, "away"), unsafe_allow_html=True)
                st.caption("⚽ goal · 🟨 yellow card · 🟥 red card · ↓ substituted · ↑ came on. "
                           "Positions follow ESPN's formation slots.")
    st.caption(f"Source: ESPN · saved {str(result.fetched_at)[:10] if result.fetched_at else 'date not available'}")
