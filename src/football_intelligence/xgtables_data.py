"""xGTables public CSV downloads: the current Premier League season and the Understat archive.

xGTables (https://www.xgtables.io) publishes Sportmonks data for the current season and an archive of
Understat data for 2017/18 to 2025/26 (fixtures with match xG, players, standings). Only `load` and
`fetch_history` use the network; the dashboard reads the saved snapshot and the saved history files.
"""

from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
import re
import time
import zipfile

import pandas as pd
import requests

from .storage import read_json, write_json
from .understat_data import PER90, PLAYER_COLUMNS, TEAM_COLUMNS, is_brighton, normalize_frame, number

BASE_URL = "https://www.xgtables.io"
USER_AGENT = "football-intelligence-platform/0.3 (personal Brighton analytics dashboard)"
COMPETITION = "epl"
SOURCE = "xGTables (Sportmonks)"
HISTORY_SOURCE = "Understat via xGTables"
HISTORY_BRIGHTON_ID = "understat:brighton"
# Catalogue paths are followed only when they look like the site's own CSV downloads.
DATA_PATH = re.compile(r"/data/v1/[a-z-]+/\d{4}/(fixtures|players|standings)\.csv")
HISTORY_DOWNLOADS = {"fixtures": "fixtures.csv", "players": "players.csv", "standings": "standings.csv",
                     "appearances": "appearances.csv", "shots": "shots.csv", "details": "details.zip"}
HISTORY_PATH = re.compile(r"[a-z-]+/\d{4}/(fixtures|players|standings|appearances|shots)\.csv|[a-z-]+/\d{4}/details\.zip")
UNDERSTAT_MATCH = re.compile(r"understat:(\d{1,12})")
# Members read from details.zip, in memory only; anything larger than this is refused (no zip bombs).
DETAIL_MEMBERS = ("match-events.csv", "match-statistics.csv")
MAX_MEMBER_BYTES = 20_000_000
APPEARANCE_FIELDS = ("understat_id", "player_id", "side", "player", "position", "minutes", "goals", "own_goals", "shots",
                     "key_passes", "assists", "xg", "xa", "yellow", "red", "roster_id", "roster_in", "roster_out",
                     "position_order")
SHOT_FIELDS = ("understat_id", "side", "minute", "player", "result", "x", "y", "understat_xg", "situation",
               "shot_type", "assisted_by")
EVENT_FIELDS = ("understat_id", "minute", "event_type", "team_side", "player", "player_id", "player_off",
                "player_off_id", "card_type", "score")
STATISTIC_FIELDS = ("understat_id", "home_shots", "away_shots", "home_shots_on_target", "away_shots_on_target",
                    "home_deep", "away_deep", "home_ppda", "away_ppda")
# Understat roles as the match page's formation slots: the prefix sets the line, L/R the side.
POSITION_CODES = {"GK": "G", "DL": "LB", "DC": "CD", "DR": "RB", "DML": "DM-L", "DMC": "DM", "DMR": "DM-R",
                  "ML": "LM", "MC": "CM", "MR": "RM", "AML": "AM-L", "AMC": "AM", "AMR": "AM-R",
                  "FWL": "F-L", "FW": "F", "FWR": "F-R"}
LINE_GROUPS = (("DL", "DC", "DR"), ("DML", "DMC", "DMR"), ("ML", "MC", "MR"), ("AML", "AMC", "AMR"), ("FWL", "FW", "FWR"))

STANDINGS_FIELDS = {"rank": "number", "club": "team", "played": "matches", "won": "wins", "drawn": "draws",
                    "lost": "loses", "goals_for": "goals", "goals_against": "ga", "points": "points",
                    "xg": "xG", "xga": "xGA", "xpts": "xPTS"}
PLAYER_FIELDS = {"player": "player", "club": "team", "appearances": "apps", "minutes": "min", "goals": "goals",
                 "assists": "a", "shots": "shots", "xg": "xG", "player_id": "player_id"}
FIXTURE_FIELDS = ("fixture_id", "kickoff_utc", "status", "home_id", "home", "away_id", "away",
                  "home_goals", "away_goals", "home_xg", "away_xg")
HISTORY_FIELDS = ("understat_id", "date", "home", "away", "score", "home_xg", "away_xg", "totals_unreliable")
# Archive columns mapped onto the local Understat export schema (PLAYER_COLUMNS / TEAM_COLUMNS).
ARCHIVE_PLAYER_FIELDS = {"player": "player", "club": "team", "position": "position", "appearances": "apps",
                         "minutes": "min", "goals": "goals", "non_penalty_goals": "NPG", "assists": "a", "xg": "xG",
                         "npxg": "NPxG", "xa": "xA", "xg_chain": "xGChain", "xg_buildup": "xGBuildup",
                         "shots": "shots", "key_passes": "key_passes", "yellow_cards": "yellow_cards",
                         "red_cards": "red_cards", "player_id": "player_id"}
ARCHIVE_STANDINGS_FIELDS = {"club": "team", "played": "matches", "won": "wins", "drawn": "draws", "lost": "loses",
                            "gf": "goals", "ga": "ga", "points": "points", "xg": "xG", "npxg": "NPxG", "xga": "xGA",
                            "npxga": "NPxGA", "ppda": "ppda", "ppda_allowed": "ppda_allowed", "deep": "deep",
                            "deep_allowed": "deep_allowed", "xpts": "xPTS"}
# Metrics the current-season source does not publish; they stay empty, never zero.
UNAVAILABLE = ("xA", "non-penalty goals and xG", "xGChain", "xGBuildup", "PPDA", "deep completions")
MODEL_NOTE = ("xG model: Sportmonks for 2026/27 onwards, Understat for earlier seasons. "
              "Compare teams and players within the same model.")


class BoundedSession:
    """Sequential GETs against xGTables with a request budget, a pause and no automatic retries."""

    def __init__(self, session=None, budget=4, pause=1.0):
        self.session = session or requests.Session()
        self.budget, self.pause, self.calls, self.last = budget, pause, 0, 0.0

    def bytes(self, path):
        if self.calls >= self.budget:
            raise ConnectionError("xGTables request budget reached.")
        time.sleep(max(0.0, self.pause - (time.monotonic() - self.last)))
        self.calls += 1
        self.last = time.monotonic()
        response = self.session.get(BASE_URL + path, headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        return response.content

    def text(self, path):
        return self.bytes(path).decode("utf-8-sig")

    def json(self, path):
        value = json.loads(self.text(path))
        if not isinstance(value, dict):
            raise ValueError("xGTables returned an unexpected catalogue.")
        return value


def read_csv(text, required, name):
    """Parse one downloaded CSV; an HTML page or a changed schema becomes a ValueError."""
    if text.lstrip().startswith("<"):
        raise ValueError(f"xGTables served a web page instead of {name}.")
    frame = pd.read_csv(StringIO(text), dtype={"fixture_id": str, "understat_id": str, "kickoff_utc": str, "date": str})
    missing = set(required) - set(frame.columns)
    if missing:
        raise ValueError(f"Missing columns in {name}: " + ", ".join(sorted(missing)))
    return frame


def season_bounds(season):
    return datetime(season, 7, 1, tzinfo=timezone.utc), datetime(season + 1, 7, 1, tzinfo=timezone.utc)


def blank(value):
    return value is None or (not isinstance(value, str) and pd.isna(value))


def club_id(value):
    """A provider club id as text; floats such as 78.0 (from a column with gaps) are accepted."""
    result = number(value, "club_id")
    if result is None or not float(result).is_integer():
        raise ValueError("Invalid xGTables club id.")
    return str(int(result))


def normalize_season(standings_csv, fixtures_csv, players_csv, season, now=None):
    """The three current-season CSVs in the dashboard's season shape (as the Understat snapshot was)."""
    now = now or datetime.now(timezone.utc)
    start, end = season_bounds(season)

    table = read_csv(standings_csv, STANDINGS_FIELDS.keys() | {"club_id"}, "standings.csv")
    if table.empty or sorted(table["rank"].tolist()) != list(range(1, len(table) + 1)):
        raise ValueError("xGTables standings positions are missing or not unique.")
    brighton = table[table["club"].map(is_brighton)]
    if len(brighton) != 1:
        raise ValueError("Brighton was not found exactly once in the xGTables standings.")
    brighton_club = club_id(brighton["club_id"].iloc[0])
    standings = normalize_frame(table.rename(columns=STANDINGS_FIELDS).reindex(columns=TEAM_COLUMNS), "standings")
    standings.sort(key=lambda row: row["number"])

    people = read_csv(players_csv, PLAYER_FIELDS.keys(), "players.csv")
    # xGTables splits a transferred player into one row per club, so a Brighton row is Brighton-only.
    people = people[people["club"].map(is_brighton)].rename(columns=PLAYER_FIELDS)
    records = []
    for rank, raw in enumerate(people.to_dict("records"), 1):
        row = {column: None for column in PLAYER_COLUMNS}
        row.update({field: raw[field] for field in PLAYER_FIELDS.values()}, number=rank)
        minutes, xg = number(row["min"], "min"), number(row["xG"], "xG")
        if xg is not None and minutes:
            row["xG90"] = xg * 90 / minutes  # The only per-90 rate whose inputs this source publishes.
        records.append(row)
    players = normalize_frame(pd.DataFrame(records, columns=PLAYER_COLUMNS + ["shots", "player_id"]), "players")
    if not players and (number(brighton["played"].iloc[0], "matches") or 0) > 0:
        raise ValueError("Missing Brighton player statistics for completed matches.")

    games = read_csv(fixtures_csv, FIXTURE_FIELDS, "fixtures.csv")
    fixtures, seen = [], set()
    for raw in games.to_dict("records"):
        home_id, away_id = club_id(raw["home_id"]), club_id(raw["away_id"])
        if brighton_club not in (home_id, away_id):
            continue
        if raw["fixture_id"] in seen:
            raise ValueError("Duplicate xGTables fixture.")
        seen.add(raw["fixture_id"])
        kickoff = datetime.fromisoformat(str(raw["kickoff_utc"]).replace("Z", "+00:00"))
        if kickoff.tzinfo is None or not start <= kickoff < end:
            raise ValueError("xGTables fixture without a timezone or outside the selected season.")
        # Only "full_time" is a result; postponed, abandoned or unknown states never become one.
        finished = raw["status"] == "full_time"
        if finished and kickoff > now:
            raise ValueError("xGTables reports a result for a future match.")
        state = "FINISHED" if finished else "SCHEDULED" if raw["status"] == "unplayed" else "POSTPONED"
        goals = (number(raw["home_goals"], "goals"), number(raw["away_goals"], "goals")) if finished else (None, None)
        if finished and None in goals:
            raise ValueError("Finished xGTables match without a score.")
        fixtures.append({"id": "xgtables:" + str(raw["fixture_id"]),
                         "homeTeam": {"id": "xgtables:" + home_id, "name": raw["home"]},
                         "awayTeam": {"id": "xgtables:" + away_id, "name": raw["away"]},
                         "utcDate": kickoff.astimezone(timezone.utc).isoformat(), "date_precision": "time",
                         "matchday": None, "status": state,
                         "score": {"fullTime": {"home": goals[0], "away": goals[1]}},
                         "expected_goals": {"home": number(raw["home_xg"], "xG") if finished else None,
                                            "away": number(raw["away_xg"], "xG") if finished else None}})
    fixtures.sort(key=lambda m: (m["utcDate"], m["id"]))
    return {"source": SOURCE, "xg_model": "Sportmonks", "season": season, "players": players,
            "standings": standings, "matches": fixtures, "brighton_team_id": "xgtables:" + brighton_club,
            "match_details_available": True,
            "notes": ["Current season: Sportmonks data published by xGTables. " + MODEL_NOTE,
                      "Not published for this season: " + ", ".join(UNAVAILABLE) + ". These fields stay empty."]}


def season_paths(catalog, season):
    """The three CSV paths the catalogue lists for one Premier League season."""
    for competition in catalog.get("competitions") or []:
        if competition.get("slug") != COMPETITION:
            continue
        for entry in competition.get("seasons") or []:
            if entry.get("year") == season:
                paths = {kind: entry.get(f"{kind}_csv") for kind in ("standings", "fixtures", "players")}
                if not all(isinstance(p, str) and DATA_PATH.fullmatch(p) for p in paths.values()):
                    raise ValueError("Unexpected xGTables download paths.")
                return paths
    raise ValueError("xGTables does not list this Premier League season.")


def load(season, root=None, session=None, now=None):
    """One live snapshot: the catalogue plus three CSVs, at most four requests."""
    session = session or BoundedSession()
    paths = season_paths(session.json("/data/index.json"), season)
    return normalize_season(session.text(paths["standings"]), session.text(paths["fixtures"]),
                            session.text(paths["players"]), season, now)


# Understat archive (fixtures with match xG, players, standings), published by xGTables -----------

HISTORY_FILE = re.compile(r"season-(\d{4})\.json")


def history_dir(root):
    return root / "data" / "history" / "understat"


def history_path(root, season):
    return history_dir(root) / f"season-{int(season)}.json"


def history_seasons(root):
    """Start years with a saved archive file; never reads the network."""
    return sorted(int(m[1]) for p in history_dir(root).glob("season-*.json") if (m := HISTORY_FILE.fullmatch(p.name)))


def read_history(root, season):
    data = read_json(history_path(root, season))
    return data if all(isinstance(data.get(k), list) for k in ("matches", "players", "standings")) else None


def history_match_path(root, match_id):
    found = UNDERSTAT_MATCH.fullmatch(str(match_id))
    if not found:
        raise ValueError("Invalid match id.")  # Checked before any path is built.
    return history_dir(root) / "matches" / f"match-{found[1]}.json"


def read_history_match(root, match_id):
    """One saved Understat match page; never downloads."""
    return read_json(history_match_path(root, match_id)) or None


def normalize_history_players(players_csv):
    """Archive players in the local export schema: Brighton rows, combined transfer rows kept and flagged."""
    frame = read_csv(players_csv, ARCHIVE_PLAYER_FIELDS, "history players.csv").rename(columns=ARCHIVE_PLAYER_FIELDS)
    frame = frame[list(ARCHIVE_PLAYER_FIELDS.values())]
    frame.insert(0, "number", range(1, len(frame) + 1))  # Row in the source file, as in the CSV exports.
    minutes = frame["min"].where(frame["min"] > 0)  # Zero minutes: no rate, never a division by zero.
    for metric, fields in PER90.items():
        frame[metric] = sum(frame[field] for field in fields) * 90 / minutes
    return normalize_frame(frame, "players")


def normalize_history_standings(standings_csv):
    """Archive standings in the local export schema. The archive has no positions: they follow points,
    goal difference, goals scored and name."""
    frame = read_csv(standings_csv, ARCHIVE_STANDINGS_FIELDS, "history standings.csv").rename(columns=ARCHIVE_STANDINGS_FIELDS)
    frame = frame[list(ARCHIVE_STANDINGS_FIELDS.values())].assign(NPxGD=lambda f: f["NPxG"] - f["NPxGA"])
    frame = frame.assign(gd=frame["goals"] - frame["ga"]).sort_values(
        ["points", "gd", "goals", "team"], ascending=[False, False, False, True]).drop(columns="gd")
    frame.insert(0, "number", range(1, len(frame) + 1))
    rows = normalize_frame(frame, "standings")
    if sum(is_brighton(row["team"]) for row in rows) != 1:
        raise ValueError("Brighton was not found exactly once in the archive standings.")
    return rows


def understat_team(name):
    return {"id": HISTORY_BRIGHTON_ID if is_brighton(name) else "understat:" + str(name).strip().casefold(),
            "name": str(name).strip()}


def normalize_history(fixtures_csv, season):
    """Brighton's Understat fixtures for one past season; unreliable xG stays empty."""
    # 2019/20 finished on 26 July 2020 after the COVID suspension, so a past season's file may run past
    # the July boundary used for the live season; no Premier League season has started before August.
    start, end = season_bounds(season)[0], datetime(season + 1, 8, 1, tzinfo=timezone.utc)
    frame = read_csv(fixtures_csv, HISTORY_FIELDS, "history fixtures.csv")
    matches, seen = [], set()
    for raw in frame.to_dict("records"):
        if not (is_brighton(raw["home"]) or is_brighton(raw["away"])):
            continue
        day = datetime.fromisoformat(str(raw["date"])[:10]).replace(tzinfo=timezone.utc)
        if not start <= day < end:
            raise ValueError("Understat history fixture outside the selected season.")
        if raw["understat_id"] in seen:
            raise ValueError("Duplicate Understat history fixture.")
        seen.add(raw["understat_id"])
        found = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(raw["score"]))
        if not found:
            raise ValueError("Understat history fixture without a score.")
        unreliable = str(raw["totals_unreliable"]).strip().lower() == "true"
        xg = {side: None if unreliable or blank(raw[f"{side}_xg"]) else number(raw[f"{side}_xg"], "xG")
              for side in ("home", "away")}
        matches.append({"id": "understat:" + str(raw["understat_id"]), "homeTeam": understat_team(raw["home"]),
                        "awayTeam": understat_team(raw["away"]),
                        # Understat gives the day only; never invent a kickoff time.
                        "utcDate": day.isoformat(), "date_precision": "day", "matchday": None, "status": "FINISHED",
                        "score": {"fullTime": {"home": int(found[1]), "away": int(found[2])}}, "expected_goals": xg})
    if not matches:
        raise ValueError("No Brighton fixtures in the Understat history file.")
    return sorted(matches, key=lambda m: (m["utcDate"], m["id"]))


def history_paths(catalog):
    """{season: {kind: path}} for archive seasons listing every download at site paths."""
    paths = {}
    for entry in catalog.get("seasons") or []:
        downloads = entry.get("downloads") or {}
        found = {kind: downloads.get(name) for kind, name in HISTORY_DOWNLOADS.items()}
        if entry.get("league") == COMPETITION and all(isinstance(p, str) and HISTORY_PATH.fullmatch(p) for p in found.values()):
            paths[int(entry["season"])] = {kind: "/history/" + path for kind, path in found.items()}
    return paths


def zip_members(data, names):
    """Read the named CSV members of a downloaded zip in memory; a missing or oversized member is refused."""
    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = {}
        for name in names:
            info = archive.getinfo(name)  # KeyError when missing.
            if info.file_size > MAX_MEMBER_BYTES:
                raise ValueError(f"{name} in details.zip is larger than expected.")
            members[name] = archive.read(info).decode("utf-8-sig")
        return members


def optional(value):
    return None if blank(value) else value


def key(value):
    """An archive id as text, whether pandas read it as 1726 or 1726.0; None when missing or zero."""
    return None if blank(value) or float(value) == 0 else str(int(float(value)))


def formation(starters):
    """Understat roles grouped from defence to attack, e.g. 4-2-3-1; None when they do not add up to ten."""
    counts = [sum(starters["position"].isin(group)) for group in LINE_GROUPS]
    roles = set(starters["position"])
    if counts[1] and "DMC" not in roles and not roles & {"ML", "MR"}:
        # Wing-backs recorded as DML/DMR beside central midfielders form one line: 3-4-2-1, not 3-2-2-2-1.
        counts[2], counts[1] = counts[2] + counts[1], 0
    return "-".join(str(c) for c in counts if c) if sum(counts) == 10 else None


def build_lineup(rows, events, side):
    """One side's players in the match page shape; Understat lists only the substitutes who came on."""
    starters = rows[rows["position"] != "Sub"]
    if len(starters) != 11 or (starters["position"] == "GK").sum() != 1:
        raise ValueError(f"The {side} lineup does not have eleven starters with one goalkeeper.")
    # roster_in on a player names the roster row that replaced them; roster_out on a substitute, the one replaced.
    names = {key(r): n for r, n in zip(rows["roster_id"], rows["player"])}
    swaps = events[(events["event_type"] == "substitution") & (events["team_side"] == side)]
    on_minute = {key(p): f"{int(m)}'" for p, m in zip(swaps["player_id"], swaps["minute"])}
    off_minute = {key(p): f"{int(m)}'" for p, m in zip(swaps["player_off_id"], swaps["minute"])}
    players = []
    for raw in rows.sort_values("position_order", kind="stable").to_dict("records"):
        starter, pid = raw["position"] != "Sub", key(raw["player_id"])
        subbed_out = key(raw["roster_in"]) is not None
        # Some substitutions are missing from the archive's events; the minutes played then give the minute.
        minute, estimated = None, False
        if not starter:
            minute = on_minute.get(pid) or f"{max(90 - int(raw['minutes']), 1)}'"
            estimated = pid not in on_minute
        elif subbed_out:
            minute = off_minute.get(pid) or f"{int(raw['minutes'])}'"
            estimated = pid not in off_minute
        players.append({"name": raw["player"], "jersey": None,
                        "position": POSITION_CODES.get(raw["position"], raw["position"]) if starter else None,
                        "understat_position": raw["position"], "starter": starter, "subbed_in": not starter,
                        "subbed_out": subbed_out, "replaced": None if starter else names.get(key(raw["roster_out"])),
                        "sub_minute": minute, "sub_minute_estimated": estimated,
                        "minutes": int(raw["minutes"]), "goals": int(raw["goals"]), "own_goals": int(raw["own_goals"]),
                        "assists": int(raw["assists"]), "shots": int(raw["shots"]), "key_passes": int(raw["key_passes"]),
                        "xg": float(raw["xg"]), "xa": float(raw["xa"]), "yellow": int(raw["yellow"]), "red": int(raw["red"])})
    return {"formation": formation(starters), "players": players}


def goal_kind(shot):
    return "own_goal" if shot["result"] == "OwnGoal" else "penalty_goal" if shot["situation"] == "Penalty" else "goal"


def check_final_score(match, running):
    final = match["score"]["fullTime"]
    if tuple(running) != (final["home"], final["away"]):
        raise ValueError("Goal events do not add up to the final score.")


def goals_from_shots(match, shots):
    """Goals rebuilt from shots when the archive has no event list for a match. An own-goal shot is listed
    for its scorer's side and counts for the other one."""
    timeline, running = [], {"home": 0, "away": 0}
    for shot in sorted(shots.to_dict("records"), key=lambda s: int(s["minute"])):
        if shot["result"] not in ("Goal", "OwnGoal"):
            continue
        side = {"h": "home", "a": "away"}[shot["side"]]
        credited = side if shot["result"] == "Goal" else {"home": "away", "away": "home"}[side]
        running[credited] += 1
        minute = int(shot["minute"])
        timeline.append({"minute": f"{minute}'", "seconds": minute * 60, "kind": goal_kind(shot), "side": credited,
                         "player": shot["player"], "other": optional(shot["assisted_by"]) if shot["result"] == "Goal" else None,
                         "text": None})
    check_final_score(match, (running["home"], running["away"]))
    return timeline


def build_events(match, events, shots):
    """Goals, cards and substitutions, and where they come from ("events", or "shots" when the archive has
    no event list). The scoring side follows the running score, so an own goal is shown for the team it
    counted for; penalties and own goals are recognised from the matching shot."""
    if events.empty:
        return goals_from_shots(match, shots), "shots"
    goal_shots = {(s["player"], int(s["minute"])): s for s in shots.to_dict("records") if s["result"] in ("Goal", "OwnGoal")}
    def order(raw):
        # Two goals in one minute can be listed out of order (2-1 before 2-0): the running score decides.
        found = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(raw["score"])) if raw["event_type"] == "goal" else None
        return int(raw["minute"]), int(found[1]) + int(found[2]) if found else 0

    timeline, running = [], (0, 0)
    for raw in sorted(events.to_dict("records"), key=order):
        minute = int(raw["minute"])
        entry = {"minute": f"{minute}'", "seconds": minute * 60, "player": raw["player"], "other": None, "text": None}
        if raw["event_type"] == "goal":
            if blank(raw["score"]):
                # Understat lists some goals without a score (e.g. one ruled out, a goal in a 0-0):
                # they did not count, so they are left out and the running score stays as it was.
                continue
            found = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(raw["score"]))
            score = (int(found[1]), int(found[2])) if found else None
            if score == (running[0] + 1, running[1]):
                entry["side"] = "home"
            elif score == (running[0], running[1] + 1):
                entry["side"] = "away"
            else:
                raise ValueError("Goal events do not follow the running score.")
            running = score
            shot = goal_shots.get((raw["player"], minute))
            entry["kind"] = goal_kind(shot) if shot else "goal"
            if entry["kind"] == "goal" and shot:
                entry["other"] = optional(shot["assisted_by"])
        elif raw["event_type"] == "card":
            entry.update(kind="red_card" if raw["card_type"] == "red" else "yellow_card", side=raw["team_side"])
        elif raw["event_type"] == "substitution":
            entry.update(kind="substitution", side=raw["team_side"], other=optional(raw["player_off"]))
        else:
            continue
        timeline.append(entry)
    check_final_score(match, running)
    return timeline, "events"


def build_match_page(match, season, players, events, statistics, shots):
    """A saved Understat match in the shape of an ESPN match page, plus shots and player xG."""
    home, away = match["homeTeam"], match["awayTeam"]
    sides = {"h": "home", "a": "away"}
    lineups = {sides[code]: build_lineup(players[players["side"] == code], events, sides[code]) for code in ("h", "a")}
    xg = match["expected_goals"]
    stats = [{"key": "expectedGoals", "label": "Expected goals (xG)", "home": xg["home"], "away": xg["away"], "percent": False}]
    if not statistics.empty:
        row = statistics.iloc[0]
        for key, label, field in (("totalShots", "Shots", "shots"), ("shotsOnTarget", "Shots on target", "shots_on_target"),
                                  ("deep", "Deep completions", "deep"), ("ppda", "PPDA (lower = more pressing)", "ppda")):
            stats.append({"key": key, "label": label, "home": number(row[f"home_{field}"], key),
                          "away": number(row[f"away_{field}"], key), "percent": False})
    shot_rows = [{"side": sides[s["side"]], "minute": int(s["minute"]), "player": s["player"], "result": s["result"],
                  "x": float(s["x"]), "y": float(s["y"]), "xg": float(s["understat_xg"]), "situation": optional(s["situation"]),
                  "shot_type": optional(s["shot_type"]), "assisted_by": optional(s["assisted_by"])}
                 for s in shots.to_dict("records")]
    timeline, events_origin = build_events(match, events, shots)
    for side_name, lineup in lineups.items():
        for player in lineup["players"]:
            if player["subbed_in"] and player["sub_minute_estimated"]:
                # A substitution the events do not list: shown at the minute derived from minutes played.
                minute = int(player["sub_minute"].rstrip("'"))
                timeline.append({"minute": player["sub_minute"], "seconds": minute * 60 + 59, "kind": "substitution",
                                 "side": side_name, "player": player["name"], "other": player["replaced"],
                                 "text": "Minute estimated from minutes played."})
    timeline.sort(key=lambda event: event["seconds"])
    return {"id": match["id"], "source": HISTORY_SOURCE, "season": season, "events_origin": events_origin,
            "season_name": f"Premier League {season}/{str(season + 1)[-2:]}",
            "date": match["utcDate"], "date_precision": "day", "status": "FINISHED",
            "home": {**home, "score": match["score"]["fullTime"]["home"], "halftime": None},
            "away": {**away, "score": match["score"]["fullTime"]["away"], "halftime": None},
            "venue": None, "attendance": None, "referee": None,
            "stats": stats, "events": timeline, "lineups": lineups, "shots": shot_rows}


def match_pages(matches, season, appearances_csv, shots_csv, details_zip):
    """Match pages for Brighton's fixtures; returns (pages, skipped ids). A match failing its checks is skipped."""
    members = zip_members(details_zip, DETAIL_MEMBERS)
    players = read_csv(appearances_csv, APPEARANCE_FIELDS, "appearances.csv")
    shots = read_csv(shots_csv, SHOT_FIELDS, "shots.csv")
    events = read_csv(members["match-events.csv"], EVENT_FIELDS, "match-events.csv")
    statistics = read_csv(members["match-statistics.csv"], STATISTIC_FIELDS, "match-statistics.csv")
    pages, skipped = {}, []
    for match in matches:
        uid = match["id"].split(":", 1)[1]
        try:
            pages[uid] = build_match_page(match, season, players[players["understat_id"] == uid],
                                          events[events["understat_id"] == uid], statistics[statistics["understat_id"] == uid],
                                          shots[shots["understat_id"] == uid])
        except (ValueError, KeyError, TypeError):
            skipped.append(match["id"])
    return pages, skipped


def fetch_history(root, seasons, session=None, now=None, log=print):
    """Save each past season from the Understat archive: Brighton's fixtures, player rows, the full table
    and a page per Brighton match (lineups, events, team statistics, shots).

    A season is written only when every file downloads and fixtures, players and standings validate; a single
    match failing its own checks gets no page. Returns the failed seasons.
    """
    now = now or datetime.now(timezone.utc)
    session = session or BoundedSession(budget=1 + len(HISTORY_DOWNLOADS) * len(seasons))
    paths = history_paths(session.json("/history/index.json"))
    failed = []
    for season in seasons:
        if season not in paths:
            log(f"{season}/{season + 1}: not in the xGTables Understat archive")
            failed.append(season)
            continue
        files = paths[season]
        try:
            matches = normalize_history(session.text(files["fixtures"]), season)
            players = normalize_history_players(session.text(files["players"]))
            standings = normalize_history_standings(session.text(files["standings"]))
            pages, skipped = match_pages(matches, season, session.text(files["appearances"]), session.text(files["shots"]),
                                         session.bytes(files["details"]))
        except (requests.RequestException, zipfile.BadZipFile, ValueError, KeyError, TypeError) as error:
            log(f"{season}/{season + 1}: failed ({type(error).__name__}: {str(error)[:200]})")
            failed.append(season)
            continue
        # Pages first, season last: a season file never links to pages that were not written.
        for uid, page in pages.items():
            write_json(history_match_path(root, "understat:" + uid), {**page, "fetched_at": now.isoformat()})
        write_json(history_path(root, season), {"source": HISTORY_SOURCE, "season": season, "fetched_at": now.isoformat(),
                                                "matches": matches, "players": players, "standings": standings})
        with_xg = sum(m["expected_goals"]["home"] is not None for m in matches)
        combined = sum(p["multi_club"] for p in players)
        log(f"{season}/{season + 1}: {len(matches)} Brighton fixtures ({with_xg} with match xG, {len(pages)} match pages"
            + (f", skipped {', '.join(skipped)}" if skipped else "") + f"), "
            f"{len(players)} Brighton player rows ({combined} combining clubs), {len(standings)} teams")
    return failed
