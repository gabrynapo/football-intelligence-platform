"""ESPN fixtures and match pages: normalisation, saving, xG linking and the season source."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.espn_data import (attach_expected_goals, fetch_season, fetch_standings, logo_url, normalize_schedule,
                                             normalize_standings, normalize_summary, read_match, read_season,
                                             read_standings, team_logos)
from football_intelligence.understat_data import UnderstatSource
from espn_fixtures import schedule_2024, schedule_event, standings_2026, summary_900, write_espn, write_espn_standings
from understat_fixtures import NOW, write_season
from xgtables_fixtures import live_data


class NormalizeTests(unittest.TestCase):
    def test_schedule_statuses_scores_and_finished_copy_wins(self):
        upcoming = {"events": [schedule_event("901", "2024-08-24T16:30Z", "363", "331", state="in"),
                               schedule_event("902", "2024-08-31T14:00Z", "331", "363", state="pre")]}
        matches = normalize_schedule([schedule_2024(), upcoming], 2024)
        self.assertEqual([(m["id"], m["status"]) for m in matches],
                         [("espn:900", "FINISHED"), ("espn:901", "FINISHED"), ("espn:902", "SCHEDULED")])
        self.assertEqual(matches[0]["score"]["fullTime"], {"home": 2, "away": 1})
        self.assertEqual(matches[0]["homeTeam"], {"id": "espn:331", "name": "Brighton & Hove Albion", "shortName": "Brighton"})
        self.assertEqual(matches[2]["score"]["fullTime"], {"home": None, "away": None})
        live = normalize_schedule([upcoming], 2024)[0]
        self.assertEqual((live["status"], live["score"]["fullTime"]["home"]), ("IN_PLAY", None))  # Never a result.

    def test_schedule_rejects_wrong_season_other_clubs_and_missing_scores(self):
        for event in (schedule_event("1", "2025-07-02T14:00Z", "331", "359", (1, 0)),
                      schedule_event("2", "2024-09-01T14:00Z", "359", "363", (1, 0)),
                      schedule_event("3", "2024-09-01T14:00Z", "331", "359")):
            with self.subTest(event=event["id"]), self.assertRaises(ValueError):
                normalize_schedule([{"events": [event]}], 2024)

    def test_summary_header_stats_timeline_and_lineups(self):
        match = normalize_summary(summary_900())
        self.assertEqual((match["id"], match["status"], match["referee"], match["attendance"]),
                         ("espn:900", "FINISHED", "Test Referee", 31000))
        self.assertEqual((match["home"]["score"], match["home"]["halftime"], match["away"]["halftime"]), (2, 1, 0))
        possession = match["stats"][0]
        self.assertEqual((possession["home"], possession["away"], possession["percent"]), (61.5, 38.5, True))
        self.assertEqual([(e["minute"], e["kind"], e["side"]) for e in match["events"]],
                         [("20'", "goal", "home"), ("34'", "yellow_card", "away"), ("65'", "substitution", "home"),
                          ("80'", "penalty_goal", "away"), ("83'", "own_goal", "home")])
        self.assertEqual((match["events"][0]["player"], match["events"][0]["other"]), ("<b>Scorer</b>", "Creator"))
        home = match["lineups"]["home"]
        self.assertEqual(home["formation"], "4-2-3-1")
        self.assertEqual([p["name"] for p in home["players"]], ["<b>Scorer</b>", "Bench Albion", "Unused Albion"])
        self.assertEqual((home["players"][1]["replaced"], home["players"][1]["sub_minute"]), ("<b>Scorer</b>", "65'"))
        self.assertNotIn("commentary", match)  # Not shown on the match page, so not kept.

    def test_standings_rows_and_validation(self):
        table = normalize_standings(standings_2026(), 2026)
        self.assertEqual(table[0], {"number": 1, "team": "Brighton & Hove Albion", "team_id": "espn:331", "matches": 3,
                                    "wins": 2, "draws": 1, "loses": 0, "goals": 5, "ga": 1, "points": 7})
        with self.assertRaises(ValueError):
            normalize_standings(standings_2026(), 2025)  # Another season's table is never used.
        broken = standings_2026()
        broken["children"][0]["standings"]["entries"][0]["stats"][1]["value"] = 9.0  # Wins no longer add up.
        with self.assertRaises(ValueError):
            normalize_standings(broken, 2026)

    def test_understat_xg_attaches_by_day_and_side_only(self):
        espn = normalize_schedule([schedule_2024()], 2024)
        understat = [{"utcDate": "2024-08-17T00:00:00+00:00", "status": "FINISHED", "homeTeam": {"id": "understat:220"},
                      "expected_goals": {"home": 1.7, "away": 0.5}},
                     {"utcDate": "2024-08-24T00:00:00+00:00", "status": "FINISHED", "homeTeam": {"id": "understat:220"},
                      "expected_goals": {"home": 0.4, "away": 0.9}}]  # Brighton home here, away in ESPN: no link.
        linked = attach_expected_goals(espn, understat, "understat:220")
        self.assertEqual([m["expected_goals"] for m in linked],
                         [{"home": 1.7, "away": 0.5}, {"home": None, "away": None}])


class SavedDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_fetch_saves_finished_match_details_once(self):
        session = Mock()
        session.get.side_effect = lambda path, **params: schedule_2024() if "schedule" in path else summary_900()
        now = datetime(2026, 10, 13, tzinfo=timezone.utc)
        fetch_season(self.root, 2024, session, now=now, log=lambda message: None)
        calls = [c.args[0] for c in session.get.call_args_list]
        self.assertEqual(calls, ["/teams/331/schedule", "/summary", "/summary"])  # No fixture list for a past season.
        self.assertEqual(len(read_season(self.root, 2024)["matches"]), 2)
        self.assertEqual(read_match(self.root, "espn:900")["home"]["score"], 2)
        session.get.reset_mock()
        fetch_season(self.root, 2024, session, now=now, log=lambda message: None)
        self.assertEqual([c.args[0] for c in session.get.call_args_list], ["/teams/331/schedule"])

    def test_past_season_fetch_saves_only_its_table_and_never_overrides_the_record(self):
        session = Mock()
        session.get.side_effect = lambda path, **params: standings_2026(brighton_played=38) | {"children": [
            {"standings": {**standings_2026(38)["children"][0]["standings"], "season": params["season"]}}]}
        fetch_standings(self.root, 2024, session, now=datetime(2026, 11, 29, tzinfo=timezone.utc), log=lambda m: None)
        self.assertEqual([c.kwargs for c in session.get.call_args_list], [{"season": 2024}])  # One request.
        self.assertIsNone(read_season(self.root, 2024))  # No fixtures or match pages from ESPN.
        self.assertEqual(read_standings(self.root, 2024)["table"][0]["matches"], 38)
        write_season(self.root, 2024)  # The CSV table has 38 Brighton matches too, but the switch is live-only.
        data = UnderstatSource(self.root, clock=lambda: NOW, live_loader=Mock(side_effect=live_data)).season(2024).data
        self.assertEqual((data["record"]["source"], data["league_table"]), ("Understat CSV", None))
        self.assertEqual(team_logos(["Brighton", "Arsenal"], self.root, 2024)["Arsenal"], logo_url("espn:359"))

    def test_current_season_fetch_also_saves_the_table(self):
        session = Mock()
        session.get.side_effect = lambda path, **params: (standings_2026() if path.endswith("/standings")
                                                          else {"events": []} if "schedule" in path else summary_900())
        fetch_season(self.root, 2026, session, now=datetime(2026, 11, 29, tzinfo=timezone.utc), log=lambda message: None)
        self.assertEqual(read_standings(self.root, 2026)["table"][0]["points"], 7)

    def test_newer_espn_record_replaces_results_but_not_expected_metrics(self):
        loader = Mock(side_effect=live_data)
        source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=loader)
        write_espn_standings(self.root, brighton_played=1)  # Same matches as the live source: it stays.
        data = source.season(2026).data
        self.assertEqual((data["record"]["source"], data["record"]["points"]), ("xGTables (Sportmonks)", 3))
        self.assertIsNone(data["league_table"])
        write_espn_standings(self.root, brighton_played=3)  # ESPN is two matches ahead.
        data = source.season(2026).data
        self.assertEqual({k: data["record"][k] for k in ("source", "matches", "points", "number", "goals")},
                         {"source": "ESPN", "matches": 3, "points": 7, "number": 1, "goals": 5})
        self.assertEqual(data["team"]["xG"], 1.7)  # Expected metrics remain the live source's own.
        self.assertEqual(len(data["league_table"]), 2)
        self.assertTrue(any("xGTables (Sportmonks) after 1 matches" in note for note in data["notes"]))

    def test_crests_match_names_to_saved_espn_clubs_only_when_unique(self):
        write_espn(self.root)  # 2024 clubs: Brighton & Hove Albion, Arsenal, Chelsea.
        logos = team_logos(["Brighton", "Arsenal", "Chelsea FC", "Albion", "Newcastle United"], self.root, 2024)
        self.assertEqual(logos, {"Brighton": logo_url("espn:331"), "Arsenal": logo_url("espn:359"),
                                 "Chelsea FC": logo_url("espn:363"), "Albion": logo_url("espn:331")})
        self.assertEqual(logo_url("espn:331"), "https://a.espncdn.com/i/teamlogos/soccer/500/331.png")
        self.assertIsNone(logo_url("understat:220"))
        self.assertEqual(team_logos(["Brighton"], self.root, 2019), {})  # No ESPN files for that season.

    def test_source_uses_espn_fixtures_and_serves_match_pages(self):
        write_season(self.root, 2024)
        write_espn(self.root)
        loader = Mock(side_effect=live_data)
        source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=loader)
        season = source.season(2024).data
        self.assertTrue(season["match_details_available"])
        self.assertEqual(season["brighton_team_id"], "espn:331")
        self.assertEqual([m["id"] for m in season["matches"]], ["espn:900", "espn:901"])
        self.assertTrue(any("ESPN" in note for note in season["notes"]))
        self.assertEqual(source.match("espn:900").data["venue"], "American Express Stadium")
        self.assertEqual(source.match("espn:999").error_code, "missing_data")
        self.assertEqual(source.match("../secret").error_code, "invalid_match")
        loader.assert_not_called()  # Historical seasons and match pages never fetch.


if __name__ == "__main__":
    unittest.main()
