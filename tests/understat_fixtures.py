"""Synthetic Understat CSV fixtures; no real player data or credentials."""
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

NOW = datetime(2026, 10, 13, 12, tzinfo=timezone.utc).timestamp()


def player_row(name="Test Albion", team="Brighton", rank=1):
    return {"number": rank, "player": name, "team": team, "apps": 10, "min": 900, "goals": 5, "NPG": 4, "a": 3,
            "xG": 4.25, "NPxG": 3.49, "xA": 2.75, "xGChain": 7.1, "xGBuildup": 2.3,
            "xG90": 0.43, "NPxG90": 0.35, "xA90": 0.28, "xG90xA90": 0.70,
            "NPxG90xA90": 0.62, "xGChain90": 0.71, "xGBuildup90": 0.23}


def team_row(team="Brighton", rank=1):
    return {"number": rank, "team": team, "matches": 38, "wins": 18, "draws": 8, "loses": 12,
            "goals": 72, "ga": 53, "points": 62, "xG": 77.72, "NPxG": 73.16, "xGA": 50.15,
            "NPxGA": 43.98, "NPxGD": 29.18, "ppda": 8.93, "ppda_allowed": 15.01,
            "deep": 362, "deep_allowed": 231, "xPTS": 70.86}


def write_season(root, season=2024, transfers=True):
    directory = Path(root) / "data"
    directory.mkdir(parents=True, exist_ok=True)
    players = [player_row(), player_row("Other Player", "Arsenal", 2), player_row("Another Albion", rank=3)]
    if transfers:
        players.append(player_row("Transfer Player", "Arsenal, Brighton", 4))
    pd.DataFrame(players).to_csv(directory / f"pl-players_{season}-{season + 1}.csv", sep=";", index=False)
    pd.DataFrame([team_row(), team_row("Arsenal", 2)]).to_csv(directory / f"pl-standings_{season}-{season + 1}.csv", sep=";", index=False)
