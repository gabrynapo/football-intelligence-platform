"""Download ESPN data: the current season's fixtures and match pages, and past seasons' tables for crests.

Usage: python scripts/fetch_matches.py [season ...]   (default: 2017 to the current season)
The current season gets fixtures, the league table and the detail of every finished match (finished
matches already saved are skipped). A past season gets only its final table (one request), used to match
club names to ESPN crests: its fixtures and match pages come from scripts/fetch_history.py.
"""
from pathlib import Path
import sys

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.espn_data import PoliteSession, fetch_season, fetch_standings
from football_intelligence.storage import ROOT
from football_intelligence.understat_data import current_season

if __name__ == "__main__":
    current = current_season()
    seasons = [int(arg) for arg in sys.argv[1:]] or list(range(2017, current + 1))
    if any(not 2000 <= season <= current for season in seasons):
        raise SystemExit(f"Seasons must be start years between 2000 and {current}.")
    session = PoliteSession(requests.Session())
    failed = []
    for season in seasons:
        try:
            (fetch_season if season == current else fetch_standings)(ROOT, season, session)
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            failed.append(season)
            print(f"{season}/{season + 1}: failed ({type(error).__name__}: {str(error)[:200]})")
    if failed:
        raise SystemExit(1)
