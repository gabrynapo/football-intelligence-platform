"""Download Brighton's Premier League fixtures and match details from ESPN's public API.

Usage: python scripts/fetch_matches.py [season ...]   (default: 2021 to the current season)
Finished matches already saved are skipped, so a re-run only adds new results.
"""
from pathlib import Path
import sys

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.espn_data import PoliteSession, fetch_season
from football_intelligence.storage import ROOT
from football_intelligence.understat_data import current_season

if __name__ == "__main__":
    current = current_season()
    seasons = [int(arg) for arg in sys.argv[1:]] or list(range(2021, current + 1))
    if any(not 2000 <= season <= current for season in seasons):
        raise SystemExit(f"Seasons must be start years between 2000 and {current}.")
    session = PoliteSession(requests.Session())
    failed = []
    for season in seasons:
        try:
            fetch_season(ROOT, season, session)
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            failed.append(season)
            print(f"{season}/{season + 1}: failed ({type(error).__name__}: {str(error)[:200]})")
    if failed:
        raise SystemExit(1)
