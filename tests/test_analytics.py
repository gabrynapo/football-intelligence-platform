"""Match and league analytics: per-match values, direction, ties and missing data."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.analytics import league_ranks, match_rows, per_match, summary

NOW = datetime(2026, 10, 13, tzinfo=timezone.utc)


def fixture(match_id, day, home, away, score, xg, finished=True):
    return {"id": match_id, "utcDate": f"2026-{day}T00:00:00+00:00", "status": "FINISHED" if finished else "SCHEDULED",
            "homeTeam": {"id": home, "name": home}, "awayTeam": {"id": away, "name": away},
            "score": {"fullTime": {"home": score[0], "away": score[1]}},
            "expected_goals": {"home": xg[0], "away": xg[1]}}


class MatchRowTests(unittest.TestCase):
    def setUp(self):
        self.rows = match_rows({"matches": [
            fixture("m1", "08-16", "BHA", "ARS", (2, 0), (1.7, 0.5)),
            fixture("m2", "08-23", "CHE", "BHA", (1, 1), (2.1, 0.9)),       # Away: xG must be swapped.
            fixture("m3", "08-30", "BHA", "LIV", (0, 0), (None, None)),     # Finished, xG not supplied.
            fixture("m4", "11-30", "BHA", "MCI", (None, None), (None, None), finished=False),
        ]}, "BHA", now=NOW)

    def test_expected_goals_follow_brighton_side(self):
        self.assertEqual([(r["xg"], r["xga"]) for r in self.rows],
                         [(1.7, 0.5), (0.9, 2.1), (None, None), (None, None)])

    def test_summary_by_venue_never_sums_partial_expected_goals(self):
        home = summary([r for r in self.rows if r["venue"] == "Home"])
        away = summary([r for r in self.rows if r["venue"] == "Away"])
        self.assertEqual((home["played"], home["points"], home["clean_sheets"]), (2, 4, 2))
        self.assertIsNone(home["xg"])  # One home match lacks xG: the total is unknown, not 1.7.
        self.assertEqual((away["played"], away["points"], away["xg"], away["xga"]), (1, 1, 0.9, 2.1))
        self.assertIsNone(summary([])["xg"])


def team(name, matches, points, xG, xGA, ppda):
    return {"team": name, "matches": matches, "points": points, "xPTS": None, "xG": xG, "xGA": xGA,
            "NPxGD": None, "deep": None, "deep_allowed": None, "ppda": ppda}


class LeagueRankTests(unittest.TestCase):
    def setUp(self):
        self.table = [team("Brighton", 10, 20, 18.0, 9.0, 8.0),
                      team("Leader", 5, 15, 12.0, 4.0, 9.0),    # Fewer games: per-match values decide.
                      team("Equal", 10, 20, 15.0, 12.0, 8.0),
                      team("Unplayed", 0, 0, 0.0, 0.0, None)]
        self.ranks = {r["field"]: r for r in league_ranks(self.table, "Brighton")}

    def test_per_match_values_and_unplayed_teams(self):
        self.assertEqual(per_match(self.table[0], "xG"), 1.8)
        self.assertIsNone(per_match(self.table[3], "xG"))
        self.assertEqual(per_match(self.table[0], "ppda", divide=False), 8.0)
        self.assertEqual(self.ranks["points"]["teams"], 3)

    def test_higher_and_lower_is_better_and_ties(self):
        self.assertEqual(self.ranks["points"]["rank"], 2)       # 2.0 per match ties Equal, behind Leader's 3.0.
        self.assertEqual(self.ranks["points"]["percentile"], 0)
        self.assertEqual(self.ranks["xG"]["rank"], 2)           # 1.8 behind Leader's 2.4, ahead of Equal's 1.5.
        self.assertEqual(self.ranks["xG"]["percentile"], 50)
        self.assertEqual(self.ranks["xGA"]["rank"], 2)          # 0.9 conceded: worse than 0.8, better than 1.2.
        self.assertEqual(self.ranks["ppda"]["rank"], 1)         # Lowest PPDA, shared with Equal.
        self.assertAlmostEqual(self.ranks["xG"]["league_average"], (1.8 + 2.4 + 1.5) / 3)

    def test_missing_values_are_not_ranked(self):
        self.assertIsNone(self.ranks["xPTS"]["rank"])
        self.assertIsNone(self.ranks["xPTS"]["value"])
        self.assertEqual(self.ranks["xPTS"]["teams"], 0)
        self.assertTrue(all(r["rank"] is None for r in league_ranks(self.table, "Not in table")))


if __name__ == "__main__":
    unittest.main()
