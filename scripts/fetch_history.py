"""Download Brighton's past Understat seasons from the xGTables archive.

Usage: python scripts/fetch_history.py [season ...]   (default: 2017 to the last completed season)
For each season it saves Brighton's fixtures with match xG, Brighton's player rows and the full league
table to data/history/understat/season-YYYY.json (one catalogue request plus three per season).
Local pl-*.csv exports, when present, still take precedence for players and standings.
"""
from pathlib import Path
import sys

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.storage import ROOT
from football_intelligence.understat_data import current_season
from football_intelligence.xgtables_data import fetch_history

if __name__ == "__main__":
    current = current_season()
    seasons = [int(arg) for arg in sys.argv[1:]] or list(range(2017, current))
    if any(not 2017 <= season < current for season in seasons):
        raise SystemExit(f"Seasons must be start years between 2017 and {current - 1}; the current season is live.")
    try:
        failed = fetch_history(ROOT, seasons)
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"The xGTables archive catalogue is unavailable ({type(error).__name__}: {str(error)[:200]})")
    if failed:
        raise SystemExit(1)
