"""ESPN public match data: Brighton fixtures for every season and single-match detail.

Downloads happen only in scripts/fetch_matches.py; the dashboard reads the saved files.
"""

from datetime import datetime, timezone
import re
import time

from .storage import read_json, write_json

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1"
# Standings live under a different API root than schedules and match summaries.
STANDINGS_PATH = "https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings"
BRIGHTON_ESPN_ID = "331"
BRIGHTON_ID = "espn:" + BRIGHTON_ESPN_ID
MATCH_ID = re.compile(r"espn:(\d{1,12})")
LOGO_URL = "https://a.espncdn.com/i/teamlogos/soccer/500/{}.png"
NAME_NOISE = {"fc", "afc", "and", "the"}  # Words that differ between sources without naming a different club.
PLAYER_STATS = {"totalGoals": "goals", "goalAssists": "assists", "totalShots": "shots", "shotsOnTarget": "on_target",
                "foulsCommitted": "fouls", "foulsSuffered": "fouled", "offsides": "offsides", "yellowCards": "yellow",
                "redCards": "red", "saves": "saves", "ownGoals": "own_goals"}


def season_dir(root):
    return root / "data" / "matches" / "espn"


def score(value):
    """An ESPN score: a dict with 'value', or a string; non-negative integers only."""
    if isinstance(value, dict):
        value = value.get("value", value.get("displayValue"))
    if value is None or value == "":
        return None
    result = float(value)
    if not result.is_integer() or result < 0:
        raise ValueError("Invalid ESPN score.")
    return int(result)


def number(value):
    try:
        return float(str(value).rstrip("%"))
    except (TypeError, ValueError):
        return None


def status(state):
    if state.get("completed"):
        return "FINISHED"
    return "SCHEDULED" if state.get("state") == "pre" else "IN_PLAY"


def team(competitor):
    data = competitor["team"]
    return {"id": "espn:" + str(data["id"]), "name": data.get("displayName") or data.get("name"),
            "shortName": data.get("shortDisplayName") or data.get("abbreviation")}


def sides(competitors):
    by_side = {c.get("homeAway"): c for c in competitors}
    if len(competitors) != 2 or set(by_side) != {"home", "away"}:
        raise ValueError("An ESPN match needs exactly one home and one away team.")
    return by_side["home"], by_side["away"]


def kickoff(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("ESPN match date has no timezone.")
    return date.astimezone(timezone.utc)


def normalize_schedule(raw_lists, season):
    """Brighton league fixtures in the dashboard's match shape; a finished copy beats an unfinished one."""
    matches = {}
    for raw in raw_lists:
        for event in raw.get("events", []):
            competition = event["competitions"][0]
            home, away = sides(competition["competitors"])
            if BRIGHTON_ESPN_ID not in (str(home["team"]["id"]), str(away["team"]["id"])):
                raise ValueError("ESPN schedule contains a match without Brighton.")
            date = kickoff(event["date"])
            if not datetime(season, 7, 1, tzinfo=timezone.utc) <= date < datetime(season + 1, 7, 1, tzinfo=timezone.utc):
                raise ValueError("ESPN fixture outside the selected season.")
            state = status(competition["status"]["type"])
            goals = (score(home.get("score")), score(away.get("score"))) if state == "FINISHED" else (None, None)
            if state == "FINISHED" and None in goals:
                raise ValueError("Finished ESPN match without a score.")
            match_id = "espn:" + str(event["id"])
            if match_id in matches and matches[match_id]["status"] == "FINISHED" and state != "FINISHED":
                continue
            matches[match_id] = {"id": match_id, "homeTeam": team(home), "awayTeam": team(away),
                                 "utcDate": date.isoformat(), "date_precision": "time", "matchday": None,
                                 "status": state, "score": {"fullTime": {"home": goals[0], "away": goals[1]}},
                                 "expected_goals": {"home": None, "away": None}}
    return sorted(matches.values(), key=lambda m: (m["utcDate"], m["id"]))


def event_kind(event):
    kind = event.get("type", {}).get("type", "")
    if "own-goal" in kind:
        return "own_goal"
    if event.get("scoringPlay"):
        return "penalty_goal" if "penalty" in kind else "goal"
    if "penalty" in kind and ("missed" in kind or "saved" in kind):
        return "penalty_missed"
    if "red" in kind:
        return "red_card"
    if "yellow" in kind:
        return "yellow_card"
    if "substitution" in kind:
        return "substitution"
    return None  # Kick-off, half-time and similar markers are not incidents.


def athletes(event):
    return [p.get("athlete", {}).get("displayName") for p in event.get("participants", [])]


def lineup(roster):
    players = []
    for entry in roster.get("roster", []):
        stats = {s.get("name"): s.get("value") for s in entry.get("stats") or []}
        plays = [p.get("clock", {}).get("displayValue") for p in entry.get("plays") or [] if p.get("substitution")]
        replaced = (entry.get("subbedInFor") or {}).get("athlete", {}).get("displayName")
        players.append({"name": entry.get("athlete", {}).get("displayName"), "jersey": entry.get("jersey"),
                        "position": (entry.get("position") or {}).get("abbreviation"),
                        "starter": bool(entry.get("starter")), "subbed_in": bool(entry.get("subbedIn")),
                        "subbed_out": bool(entry.get("subbedOut")), "replaced": replaced,
                        "sub_minute": plays[0] if plays else None,
                        **{field: stats.get(name) for name, field in PLAYER_STATS.items()}})
    players.sort(key=lambda p: (not p["starter"], not p["subbed_in"]))
    return {"formation": roster.get("formation"), "players": players}


def normalize_summary(raw):
    """One match page: header, team statistics, timeline and lineups."""
    header = raw["header"]
    competition = header["competitions"][0]
    home, away = sides(competition["competitors"])
    teams = {"home": home, "away": away}
    side_of = {str(c["team"]["id"]): side for side, c in teams.items()}
    state = status(competition["status"]["type"])
    detail = {"id": "espn:" + str(competition.get("id") or header["id"]), "date": kickoff(competition["date"]).isoformat(),
              "status": state, "season_name": (header.get("season") or {}).get("name")}
    for side, competitor in teams.items():
        halves = competitor.get("linescores") or []
        detail[side] = {**team(competitor), "score": score(competitor.get("score")) if state == "FINISHED" else None,
                        "halftime": score(halves[0]) if state == "FINISHED" and halves else None}
    info = raw.get("gameInfo") or {}
    officials = info.get("officials") or []
    detail.update(venue=(info.get("venue") or {}).get("fullName"), attendance=info.get("attendance") or None,
                  referee=officials[0].get("displayName") if officials else None)
    box = {str(t["team"]["id"]): {s["name"]: s for s in t.get("statistics", [])} for t in raw.get("boxscore", {}).get("teams", [])}
    home_stats, away_stats = box.get(str(home["team"]["id"]), {}), box.get(str(away["team"]["id"]), {})
    detail["stats"] = [{"key": name, "label": stat.get("label") or name,
                        "home": number(stat.get("displayValue")), "away": number(away_stats.get(name, {}).get("displayValue")),
                        "percent": name.lower().endswith("pct")}
                       for name, stat in home_stats.items()]
    events = []
    for event in raw.get("keyEvents", []):
        kind = event_kind(event)
        if kind is None:
            continue
        names = athletes(event) + [None, None]
        events.append({"minute": event.get("clock", {}).get("displayValue"), "seconds": event.get("clock", {}).get("value"),
                       "kind": kind, "side": side_of.get(str((event.get("team") or {}).get("id"))),
                       "player": names[0], "other": names[1], "text": event.get("text")})
    detail["events"] = events
    rosters = {r.get("homeAway"): r for r in raw.get("rosters", [])}
    detail["lineups"] = {side: lineup(rosters[side]) for side in ("home", "away") if side in rosters}
    return detail


def attach_expected_goals(espn_matches, understat_matches, understat_brighton_id):
    """Copy Understat match xG onto ESPN fixtures played on the same day with Brighton on the same side."""
    played = []
    for match in understat_matches or []:
        xg = match.get("expected_goals") or {}
        if match.get("status") == "FINISHED" and xg.get("home") is not None and xg.get("away") is not None:
            played.append((datetime.fromisoformat(match["utcDate"]).date(),
                           match["homeTeam"]["id"] == understat_brighton_id, xg))
    result = []
    for match in espn_matches:
        match = {**match, "expected_goals": {"home": None, "away": None}}
        if match["status"] == "FINISHED":
            day = datetime.fromisoformat(match["utcDate"]).date()
            home = match["homeTeam"]["id"] == BRIGHTON_ID
            # Understat dates carry no timezone, so a neighbouring day counts when it is the only candidate.
            candidates = [xg for d, h, xg in played if abs((d - day).days) <= 1 and h == home]
            if len(candidates) == 1:
                match["expected_goals"] = {"home": candidates[0]["home"], "away": candidates[0]["away"]}
        result.append(match)
    return result


def normalize_standings(raw, season):
    """ESPN's league table as standings rows (position, record, goals, points)."""
    groups = raw.get("children") or []
    if len(groups) != 1 or (groups[0].get("standings") or {}).get("season") != season:
        raise ValueError("ESPN standings are missing or for another season.")
    rows = []
    for entry in groups[0]["standings"].get("entries", []):
        stats = {s.get("name"): s.get("value") for s in entry.get("stats", [])}
        row = {"number": score(stats.get("rank")), "team": entry["team"].get("displayName"),
               "team_id": "espn:" + str(entry["team"]["id"]), "matches": score(stats.get("gamesPlayed")),
               "wins": score(stats.get("wins")), "draws": score(stats.get("ties")), "loses": score(stats.get("losses")),
               "goals": score(stats.get("pointsFor")), "ga": score(stats.get("pointsAgainst")),
               "points": score(stats.get("points"))}
        if None in row.values() or row["matches"] != row["wins"] + row["draws"] + row["loses"]:
            raise ValueError("Incomplete ESPN standings row.")
        rows.append(row)
    if sorted(r["number"] for r in rows) != list(range(1, len(rows) + 1)) or len({r["team_id"] for r in rows}) != len(rows):
        raise ValueError("ESPN standings positions or teams are not unique.")
    return sorted(rows, key=lambda r: r["number"])


def read_standings(root, season):
    data = read_json(season_dir(root) / f"standings-{int(season)}.json")
    return data if isinstance(data.get("table"), list) and data["table"] else None


def logo_url(team_id):
    """ESPN's public club crest for an 'espn:<id>' team, loaded by the viewer's browser."""
    found = MATCH_ID.fullmatch(str(team_id or ""))
    return LOGO_URL.format(found[1]) if found else None


def name_tokens(name):
    words = re.sub(r"[^a-z0-9 ]", " ", str(name).lower().replace("&", " and ")).split()
    return frozenset(word for word in words if word not in NAME_NOISE)


def team_logos(names, root, season):
    """Crest URLs for team names (e.g. Understat's), matched to the ESPN clubs saved for that season.

    A name matches a club when all its words appear in one of the club's ESPN names, or the other way
    round ("Tottenham" / "Tottenham Hotspur"); a name matching no club or several clubs gets no crest.
    """
    clubs = {}
    for match in (read_season(root, season) or {"matches": []})["matches"]:
        for club in (match["homeTeam"], match["awayTeam"]):
            clubs.setdefault(club["id"], set()).update(n for n in (club.get("name"), club.get("shortName")) if n)
    for row in (read_standings(root, season) or {"table": []})["table"]:
        clubs.setdefault(row["team_id"], set()).add(row["team"])
    logos = {}
    for name in names:
        wanted = name_tokens(name)
        hits = {club for club, labels in clubs.items()
                if wanted and any(wanted <= name_tokens(label) or name_tokens(label) <= wanted for label in labels)}
        if len(hits) == 1:
            logos[name] = logo_url(hits.pop())
    return logos


def read_season(root, season):
    data = read_json(season_dir(root) / f"season-{int(season)}.json")
    return data if isinstance(data.get("matches"), list) else None


def read_match(root, match_id):
    found = MATCH_ID.fullmatch(str(match_id))
    if not found:
        raise ValueError("Invalid match id.")
    return read_json(season_dir(root) / f"match-{found[1]}.json") or None


class PoliteSession:
    """Sequential requests with a timeout and a pause; no automatic retries."""

    def __init__(self, session, pause=1.0):
        self.session, self.pause, self.last = session, pause, 0.0

    def get(self, path, **params):
        time.sleep(max(0.0, self.pause - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        url = path if path.startswith("https://") else BASE_URL + path
        response = self.session.get(url, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("ESPN returned an unexpected payload.")
        return data


def fetch_standings(root, season, session, now=None, log=print):
    """Save only one season's final table: a past season's clubs and crests, one request.

    Fixtures and match pages for past seasons come from the Understat archive (scripts/fetch_history.py).
    """
    now = now or datetime.now(timezone.utc)
    table = normalize_standings(session.get(STANDINGS_PATH, season=season), season)
    write_json(season_dir(root) / f"standings-{season}.json",
               {"source": "ESPN", "season": season, "fetched_at": now.isoformat(), "table": table})
    log(f"{season}/{season + 1}: ESPN table saved ({len(table)} clubs, for crests)")
    return table


def fetch_season(root, season, session, now=None, log=print):
    """Save one season's fixtures and the detail of every finished match not saved yet."""
    now = now or datetime.now(timezone.utc)
    lists = [session.get(f"/teams/{BRIGHTON_ESPN_ID}/schedule", season=season)]
    if now < datetime(season + 1, 7, 1, tzinfo=timezone.utc):
        # The default schedule lists played matches only; upcoming ones need fixture=true.
        lists.append(session.get(f"/teams/{BRIGHTON_ESPN_ID}/schedule", season=season, fixture="true"))
        # The current table is the fallback when the Understat snapshot is older.
        table = normalize_standings(session.get(STANDINGS_PATH, season=season), season)
        write_json(season_dir(root) / f"standings-{season}.json",
                   {"source": "ESPN", "season": season, "fetched_at": now.isoformat(), "table": table})
    matches = normalize_schedule(lists, season)
    write_json(season_dir(root) / f"season-{season}.json",
               {"source": "ESPN", "season": season, "fetched_at": now.isoformat(), "matches": matches})
    saved = 0
    for match in matches:
        number_id = match["id"].split(":")[1]
        path = season_dir(root) / f"match-{number_id}.json"
        # A finished match no longer changes, so it is downloaded once.
        if match["status"] != "FINISHED" or read_json(path):
            continue
        write_json(path, {**normalize_summary(session.get("/summary", event=number_id)), "fetched_at": now.isoformat()})
        saved += 1
    log(f"{season}/{season + 1}: {len(matches)} fixtures, "
        f"{sum(m['status'] == 'FINISHED' for m in matches)} finished, {saved} match details downloaded")
    return matches
