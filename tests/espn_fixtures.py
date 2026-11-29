"""Synthetic ESPN payloads shaped like the public API; no real data or network."""
from football_intelligence.espn_data import normalize_schedule, normalize_standings, normalize_summary, season_dir
from football_intelligence.storage import write_json

NAMES = {"331": ("Brighton & Hove Albion", "Brighton"), "359": ("Arsenal", "Arsenal"), "363": ("Chelsea", "Chelsea")}


def competitor(team_id, side, goals=None, halves=None):
    data = {"homeAway": side, "team": {"id": team_id, "displayName": NAMES[team_id][0],
                                       "shortDisplayName": NAMES[team_id][1]}}
    if goals is not None:
        data["score"] = {"value": float(goals), "displayValue": str(goals)}
    if halves is not None:
        data["linescores"] = [{"displayValue": str(h)} for h in halves]
    return data


def schedule_event(event_id, date, home, away, goals=(None, None), state="post"):
    return {"id": event_id, "date": date, "competitions": [{
        "competitors": [competitor(home, "home", goals[0]), competitor(away, "away", goals[1])],
        "status": {"type": {"completed": state == "post", "state": state}}}]}


def schedule_2024():
    return {"events": [schedule_event("900", "2024-08-17T14:00Z", "331", "359", (2, 1)),
                       schedule_event("901", "2024-08-24T16:30Z", "363", "331", (0, 0))]}


def player(name, jersey, position, starter=True, **extra):
    stats = [{"name": "totalGoals", "value": extra.pop("goals", 0.0)}, {"name": "yellowCards", "value": extra.pop("yellow", 0.0)}]
    return {"athlete": {"displayName": name}, "jersey": jersey, "position": {"abbreviation": position},
            "starter": starter, "subbedIn": False, "subbedOut": False, "stats": stats, **extra}


def summary_900():
    header = {"id": "900", "season": {"name": "2024-25 English Premier League"}, "competitions": [{
        "id": "900", "date": "2024-08-17T14:00Z", "status": {"type": {"completed": True, "state": "post"}},
        "competitors": [competitor("331", "home", 2, (1, 1)), competitor("359", "away", 1, (0, 1))]}]}
    stats = lambda possession, shots: [{"name": "possessionPct", "label": "Possession", "displayValue": possession},
                                       {"name": "totalShots", "label": "SHOTS", "displayValue": shots}]
    events = [
        {"type": {"type": "kickoff"}, "clock": {"value": 0, "displayValue": ""}},
        {"type": {"type": "goal"}, "scoringPlay": True, "clock": {"value": 1200, "displayValue": "20'"},
         "team": {"id": "331"}, "participants": [{"athlete": {"displayName": "<b>Scorer</b>"}},
                                                  {"athlete": {"displayName": "Creator"}}], "text": "Goal!"},
        {"type": {"type": "yellow-card"}, "clock": {"value": 2000, "displayValue": "34'"}, "team": {"id": "359"},
         "participants": [{"athlete": {"displayName": "Arsenal Defender"}}]},
        {"type": {"type": "substitution"}, "clock": {"value": 3900, "displayValue": "65'"}, "team": {"id": "331"},
         "participants": [{"athlete": {"displayName": "Bench Albion"}}, {"athlete": {"displayName": "<b>Scorer</b>"}}]},
        {"type": {"type": "penalty---scored"}, "scoringPlay": True, "clock": {"value": 4800, "displayValue": "80'"},
         "team": {"id": "359"}, "participants": [{"athlete": {"displayName": "Arsenal Striker"}}]},
        {"type": {"type": "own-goal"}, "scoringPlay": True, "clock": {"value": 5000, "displayValue": "83'"},
         "team": {"id": "331"}, "participants": [{"athlete": {"displayName": "Unlucky Defender"}}]},
    ]
    home = [player("<b>Scorer</b>", "9", "F", goals=1.0, subbedOut=True,
                   plays=[{"clock": {"displayValue": "65'"}, "substitution": True}]),
            player("Bench Albion", "18", "SUB", starter=False, subbedIn=True,
                   subbedInFor={"athlete": {"displayName": "<b>Scorer</b>"}},
                   plays=[{"clock": {"displayValue": "65'"}, "substitution": True}]),
            player("Unused Albion", "30", "SUB", starter=False)]
    away = [player("Arsenal Defender", "4", "CD", yellow=1.0)]
    return {"header": header,
            "gameInfo": {"venue": {"fullName": "American Express Stadium"}, "attendance": 31000,
                         "officials": [{"displayName": "Test Referee"}]},
            "boxscore": {"teams": [{"team": {"id": "331"}, "statistics": stats("61.5", "15")},
                                   {"team": {"id": "359"}, "statistics": stats("38.5", "7")}]},
            "keyEvents": events,
            "rosters": [{"homeAway": "home", "formation": "4-2-3-1", "roster": home},
                        {"homeAway": "away", "formation": "4-3-3", "roster": away}],
            "commentary": [{"time": {"displayValue": "1'"}, "text": "The match is under way."}]}


def standings_entry(team_id, rank, played, wins, draws, losses, goals, against, points):
    values = {"rank": rank, "gamesPlayed": played, "wins": wins, "ties": draws, "losses": losses,
              "pointsFor": goals, "pointsAgainst": against, "points": points}
    return {"team": {"id": team_id, "displayName": NAMES[team_id][0]},
            "stats": [{"name": name, "value": float(value)} for name, value in values.items()]}


def standings_2026(brighton_played=3):
    """Brighton top after `brighton_played` matches (2 wins and the rest draws), Arsenal second."""
    wins, draws = min(2, brighton_played), max(0, brighton_played - 2)
    return {"children": [{"standings": {"season": 2026, "entries": [
        standings_entry("331", 1, brighton_played, wins, draws, 0, 5, 1, 3 * wins + draws),
        standings_entry("359", 2, 3, 1, 0, 2, 2, 4, 3)]}}]}


def write_espn_standings(root, brighton_played=3):
    write_json(season_dir(root) / "standings-2026.json",
               {"source": "ESPN", "season": 2026, "fetched_at": "2026-11-29T12:00:00+00:00",
                "table": normalize_standings(standings_2026(brighton_played), 2026)})


def write_espn(root, season=2024):
    directory = season_dir(root)
    write_json(directory / f"season-{season}.json", {"source": "ESPN", "season": season, "fetched_at": "2026-10-13T12:00:00+00:00",
                                                    "matches": normalize_schedule([schedule_2024()], season)})
    write_json(directory / "match-900.json", {**normalize_summary(summary_900()), "fetched_at": "2026-10-13T12:00:00+00:00"})
