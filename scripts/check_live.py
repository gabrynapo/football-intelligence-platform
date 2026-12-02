"""Verify and cache the current season from xGTables without any API credentials."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.understat_data import UnderstatSource, current_season

if __name__ == "__main__":
    source = UnderstatSource()
    result = source.season(current_season(), refresh=True)
    if result.data:
        team = result.data["team"] or {}
        print(f"Season: {result.data['season']} ({result.data['source']}); Brighton players: {len(result.data['players'])}; "
              f"teams: {len(result.data['standings'])}; Brighton fixtures: {len(result.data['matches'])}; "
              f"Brighton: {team.get('points')} pts after {team.get('matches')} matches, xG {team.get('xG')}")
    if result.error:
        print(result.error)
        raise SystemExit(1)
