"""xGTables live season and Understat history: parsing, bounded downloads and the season source."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from football_intelligence.understat_data import UnderstatSource, player_totals, xA_label
from football_intelligence.xgtables_data import (BoundedSession, HISTORY_BRIGHTON_ID, USER_AGENT, fetch_history,
                                                 history_match_path, history_path, load, normalize_history,
                                                 normalize_season, read_history, read_history_match)
from football_intelligence.storage import write_json
from espn_fixtures import write_espn
from understat_fixtures import NOW, write_season
from xgtables_fixtures import (HISTORY_HEADER, catalog, details_zip, fixture_row, fixtures_csv, history_csv, history_files,
                               live_data, players_csv, standings_csv)

CLOCK = datetime.fromtimestamp(NOW, timezone.utc)


def event(minute, kind, side, player, score="", card=""):
    return {"provider": "Understat", "competition": "epl", "season": 2024, "fixture_id": 1, "understat_id": 26001,
            "minute": minute, "event_type": kind, "team_side": side, "player": player, "player_id": 1,
            "player_off": "", "player_off_id": "", "card_type": card, "score": score}


class FakeSession:
    """Serves catalogue, CSV text and zip bytes by path, recording every request."""

    def __init__(self, files):
        self.files, self.paths = files, []

    def bytes(self, path):
        self.paths.append(path)
        value = self.files[path]
        return value if isinstance(value, bytes) else (json.dumps(value) if isinstance(value, dict) else value).encode()

    def text(self, path):
        self.paths.append(path)
        value = self.files[path]
        return json.dumps(value) if isinstance(value, dict) else value

    def json(self, path):
        return json.loads(self.text(path))


class NormalizeSeasonTests(unittest.TestCase):
    def test_season_shape_brighton_only_and_unpublished_fields_stay_empty(self):
        data = live_data(2026)
        self.assertEqual((data["source"], data["xg_model"], data["brighton_team_id"]),
                         ("xGTables (Sportmonks)", "Sportmonks", "xgtables:78"))
        brighton = data["standings"][0]
        self.assertEqual({k: brighton[k] for k in ("number", "team", "matches", "points", "xG", "xGA", "xPTS")},
                         {"number": 1, "team": "Brighton & Hove Albion", "matches": 1, "points": 3,
                          "xG": 1.7, "xGA": 0.5, "xPTS": 2.3})
        # xGTables' xgd is total xG difference, not the non-penalty one: never relabelled.
        for field in ("NPxG", "NPxGA", "NPxGD", "ppda", "ppda_allowed", "deep", "deep_allowed"):
            self.assertIsNone(brighton[field], field)
        self.assertEqual([p["player"] for p in data["players"]], ["Current Albion"])
        player = data["players"][0]
        self.assertEqual((player["apps"], player["min"], player["a"], player["shots"], player["xG90"], player["player_id"]),
                         (1, 90, 1, 4, 1.7, 42))
        for field in ("xA", "NPxG", "NPG", "xGChain", "xGBuildup", "xA90", "xG90xA90"):
            self.assertIsNone(player[field], field)
        self.assertFalse(player["multi_club"])
        self.assertEqual(len(data["matches"]), 1)  # Arsenal v Chelsea is not a Brighton fixture.
        match = data["matches"][0]
        self.assertEqual((match["id"], match["homeTeam"]["id"], match["utcDate"], match["date_precision"], match["status"]),
                         ("xgtables:1001", "xgtables:78", "2026-08-23T14:00:00+00:00", "time", "FINISHED"))
        self.assertEqual((match["score"]["fullTime"], match["expected_goals"]),
                         ({"home": 2, "away": 0}, {"home": 1.7, "away": 0.5}))
        self.assertTrue(any("Not published for this season: xA" in note for note in data["notes"]))

    def test_unplayed_and_unknown_states_are_never_results(self):
        fixtures = fixtures_csv(fixture_row(1003, "2026-10-20T19:00:00Z", "unplayed", 19, 78),
                                fixture_row(1004, "2026-09-20T14:00:00Z", "postponed", 78, 18))
        matches = normalize_season(standings_csv(), fixtures, players_csv(), 2026, CLOCK)["matches"]
        self.assertEqual([(m["id"], m["status"], m["score"]["fullTime"]["home"]) for m in matches],
                         [("xgtables:1001", "FINISHED", 2), ("xgtables:1004", "POSTPONED", None),
                          ("xgtables:1003", "SCHEDULED", None)])

    def test_invalid_payloads_are_rejected(self):
        cases = {
            "web page": (standings_csv(), "<!DOCTYPE html><html>Down</html>", players_csv()),
            "changed schema": ("rank,team\n1,Brighton\n", fixtures_csv(), players_csv()),
            "future result": (standings_csv(), fixtures_csv(fixture_row(1005, "2026-12-30T15:00:00Z", "full_time", 78, 18, (1, 0))), players_csv()),
            "result without score": (standings_csv(), fixtures_csv(fixture_row(1006, "2026-09-01T15:00:00Z", "full_time", 78, 18)), players_csv()),
            "other season": (standings_csv(), fixtures_csv(fixture_row(1007, "2027-08-01T15:00:00Z", "unplayed", 78, 18)), players_csv()),
            "no Brighton": (standings_csv().replace("Brighton & Hove Albion", "Hove Town"), fixtures_csv(), players_csv()),
        }
        for name, (standings, fixtures, players) in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                normalize_season(standings, fixtures, players, 2026, CLOCK)


class DownloadTests(unittest.TestCase):
    def test_load_reads_the_catalogue_then_three_csvs(self):
        files = {"/data/index.json": catalog(), "/data/v1/epl/2026/standings.csv": standings_csv(),
                 "/data/v1/epl/2026/fixtures.csv": fixtures_csv(), "/data/v1/epl/2026/players.csv": players_csv()}
        session = FakeSession(files)
        data = load(2026, session=session, now=CLOCK)
        self.assertEqual(session.paths, ["/data/index.json", "/data/v1/epl/2026/standings.csv",
                                         "/data/v1/epl/2026/fixtures.csv", "/data/v1/epl/2026/players.csv"])
        self.assertEqual(data["season"], 2026)

    def test_catalogue_must_list_the_season_with_site_paths(self):
        with self.assertRaises(ValueError):
            load(2025, session=FakeSession({"/data/index.json": catalog()}), now=CLOCK)
        hostile = catalog()
        hostile["competitions"][0]["seasons"][0]["players_csv"] = "https://example.com/players.csv"
        with self.assertRaises(ValueError):
            load(2026, session=FakeSession({"/data/index.json": hostile}), now=CLOCK)

    def test_bounded_session_identifies_itself_and_stops_at_its_budget(self):
        http = Mock()
        http.get.return_value = Mock(content=b"\xef\xbb\xbfrank\n1\n")
        session = BoundedSession(http, budget=2, pause=0)
        self.assertEqual(session.text("/data/x.csv"), "rank\n1\n")  # BOM removed, UTF-8 decoded.
        session.text("/data/y.csv")
        with self.assertRaises(ConnectionError):
            session.text("/data/z.csv")
        self.assertEqual(http.get.call_count, 2)
        url, kwargs = http.get.call_args.args[0], http.get.call_args.kwargs
        self.assertEqual(url, "https://www.xgtables.io/data/y.csv")
        self.assertEqual((kwargs["headers"], kwargs["timeout"]), ({"User-Agent": USER_AGENT}, 30))


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_history_keeps_brighton_matches_by_day_and_drops_unreliable_xg(self):
        matches = normalize_history(history_csv(), 2024)
        self.assertEqual([m["id"] for m in matches], ["understat:26001", "understat:26002"])
        first = matches[0]
        self.assertEqual((first["homeTeam"]["id"], first["awayTeam"]["id"], first["utcDate"], first["date_precision"]),
                         (HISTORY_BRIGHTON_ID, "understat:arsenal", "2024-08-17T00:00:00+00:00", "day"))
        self.assertEqual((first["score"]["fullTime"], first["expected_goals"]),
                         ({"home": 2, "away": 1}, {"home": 1.85, "away": 0.75}))
        unreliable = history_csv().replace("0.4,false", "0.4,true")
        self.assertEqual(normalize_history(unreliable, 2024)[1]["expected_goals"], {"home": None, "away": None})
        with self.assertRaises(ValueError):
            normalize_history(history_csv(), 2023)  # Dates outside the season.

    def test_covid_season_ending_in_july_belongs_to_its_season(self):
        late = "\n".join([HISTORY_HEADER, "Understat,epl,2019,9,14000,2020-07-26,Burnley,Brighton,1-2,1.1,1.4,1.1,1.4,0.3,0.3,0.4,false,,"])
        self.assertEqual(normalize_history(late, 2019)[0]["utcDate"], "2020-07-26T00:00:00+00:00")
        with self.assertRaises(ValueError):
            normalize_history(late.replace("2020-07-26", "2020-08-14"), 2019)  # August belongs to the next season.

    def test_fetch_history_saves_each_season_and_reports_missing_ones(self):
        session = FakeSession(history_files(2024))
        failed = fetch_history(self.root, [2024, 2019], session=session, now=CLOCK, log=lambda message: None)
        self.assertEqual(failed, [2019])
        saved = read_history(self.root, 2024)
        self.assertEqual((saved["source"], len(saved["matches"]), len(saved["players"]), len(saved["standings"])),
                         ("Understat via xGTables", 2, 2, 3))
        self.assertEqual(session.paths, ["/history/index.json", "/history/epl/2024/fixtures.csv",
                                         "/history/epl/2024/players.csv", "/history/epl/2024/standings.csv",
                                         "/history/epl/2024/appearances.csv", "/history/epl/2024/shots.csv",
                                         "/history/epl/2024/details.zip"])
        self.assertIsNone(read_history(self.root, 2019))

    def test_a_season_is_saved_only_when_all_three_files_validate(self):
        session = FakeSession(history_files(2024, standings="<!DOCTYPE html><html>Down</html>"))
        self.assertEqual(fetch_history(self.root, [2024], session=session, now=CLOCK, log=lambda message: None), [2024])
        self.assertFalse(history_path(self.root, 2024).exists())

    def test_archive_alone_provides_a_full_past_season(self):
        loader = Mock(side_effect=live_data)
        source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=loader)
        fetch_history(self.root, [2024], session=FakeSession(history_files(2024)), now=CLOCK, log=lambda message: None)
        self.assertEqual(source.local_seasons(), [2024])  # No pl-*.csv needed for the season to be listed.
        data = source.season(2024).data
        self.assertEqual(data["source"], "Understat via xGTables")
        # The archive has no positions: points first, then goal difference (Brighton +19 beats Arsenal +10).
        self.assertEqual([(r["number"], r["team"]) for r in data["standings"]], [(1, "Chelsea"), (2, "Brighton"), (3, "Arsenal")])
        self.assertAlmostEqual(data["team"]["NPxGD"], 73.16 - 43.98)
        self.assertEqual((data["team"]["ppda"], data["team"]["deep"]), (8.93, 362))
        albion, loan = data["players"]
        self.assertEqual((albion["player"], albion["position"], albion["NPG"], albion["key_passes"]), ("Archive Albion", "F S", 4, 12))
        self.assertAlmostEqual(albion["xG90"], 0.45)  # Derived: the archive has no per-90 columns.
        self.assertAlmostEqual(albion["NPxG90xA90"], (3.74 + 1.5) / 10)
        self.assertTrue(loan["multi_club"])  # Combined transfer row kept, flagged and excluded from totals.
        self.assertIsNone(loan["xG90"])  # Zero minutes: no rate, never a division by zero.
        self.assertEqual((data["totals"]["xA"], data["totals"]["xA_complete"], data["totals"]["excluded_multi_club"]), (1.5, False, 1))
        self.assertTrue(any("League positions follow points" in note for note in data["notes"]))
        loader.assert_not_called()

    def test_local_csv_exports_take_precedence_over_the_archive(self):
        source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=Mock(side_effect=live_data))
        fetch_history(self.root, [2024], session=FakeSession(history_files(2024)), now=CLOCK, log=lambda message: None)
        write_season(self.root, 2024)
        data = source.season(2024).data
        self.assertEqual(data["source"], "Understat CSV")
        self.assertEqual(data["players"][0]["player"], "Test Albion")
        (self.root / "data/pl-players_2024-2025.csv").unlink()
        mixed = source.season(2024).data
        self.assertEqual(mixed["source"], "Understat CSV + Understat via xGTables")
        self.assertEqual(mixed["players"][0]["player"], "Archive Albion")
        self.assertEqual(mixed["team"]["xG"], 77.72)  # Standings still from the local export.

    def test_an_edited_archive_file_is_rejected_not_shown(self):
        source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=Mock(side_effect=live_data))
        fetch_history(self.root, [2024], session=FakeSession(history_files(2024)), now=CLOCK, log=lambda message: None)
        saved = read_history(self.root, 2024)
        saved["players"][0]["xG"] = -3
        write_json(history_path(self.root, 2024), saved)
        self.assertEqual(source.season(2024).error_code, "invalid_data")

    def test_saved_history_adds_match_xg_to_past_seasons_without_network(self):
        loader = Mock(side_effect=live_data)
        source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=loader)
        write_season(self.root, 2024)
        fetch_history(self.root, [2024], session=FakeSession(history_files(2024)), now=CLOCK, log=lambda message: None)
        alone = source.season(2024).data  # Without ESPN files, Understat's own list is the fixture list.
        self.assertTrue(alone["match_details_available"])
        self.assertEqual(alone["brighton_team_id"], HISTORY_BRIGHTON_ID)
        self.assertEqual([m["expected_goals"]["home"] for m in alone["matches"]], [1.85, 0.40])
        write_espn(self.root)
        kept = source.season(2024).data  # A saved ESPN schedule no longer replaces the archive for a past season.
        self.assertEqual([m["id"] for m in kept["matches"]], ["understat:26001", "understat:26002"])
        self.assertEqual([m["expected_goals"] for m in kept["matches"]],
                         [{"home": 1.85, "away": 0.75}, {"home": 0.40, "away": 0.90}])
        self.assertTrue(any("Match xG: Understat via xGTables" in note for note in kept["notes"]))
        loader.assert_not_called()


class ArchiveMatchPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = UnderstatSource(self.root, clock=lambda: NOW, live_loader=Mock(side_effect=live_data))
        self.log = []

    def fetch(self, **overrides):
        return fetch_history(self.root, [2024], session=FakeSession(history_files(2024, **overrides)), now=CLOCK,
                             log=self.log.append)

    def test_page_has_lineups_formations_events_stats_and_shots(self):
        self.assertEqual(self.fetch(), [])
        page = read_history_match(self.root, "understat:26001")
        self.assertEqual((page["season"], page["date_precision"], page["home"]["score"], page["away"]["score"]),
                         (2024, "day", 2, 1))
        home, away = page["lineups"]["home"], page["lineups"]["away"]
        self.assertEqual((home["formation"], away["formation"]), ("4-2-3-1", "4-3-3"))
        self.assertEqual([p["position"] for p in home["players"][:5]], ["G", "RB", "CD", "CD", "LB"])
        ten, sub = home["players"][8], home["players"][11]
        self.assertEqual((ten["name"], ten["subbed_out"], ten["sub_minute"]), ("Home Ten", True, "70'"))
        self.assertEqual((sub["name"], sub["replaced"], sub["sub_minute"], sub["sub_minute_estimated"]),
                         ("Home Sub", "Home Ten", "70'", True))
        self.assertEqual([(e["minute"], e["kind"], e["side"], e["player"], e["other"]) for e in page["events"]],
                         [("20'", "penalty_goal", "home", "Home Scorer", None),
                          ("30'", "yellow_card", "away", "Away Defender", None),
                          ("55'", "own_goal", "home", "Away Defender", None),  # Shown for the team it counted for.
                          ("70'", "substitution", "home", "Home Sub", "Home Ten"),  # Estimated: not in the events.
                          ("80'", "goal", "away", "Away Striker", "Away Mid")])
        stats = {s["key"]: (s["home"], s["away"]) for s in page["stats"]}
        self.assertEqual((stats["expectedGoals"], stats["totalShots"], stats["ppda"]), ((1.85, 0.75), (2, 1), (8.5, 12.25)))
        self.assertEqual([(s["side"], s["minute"], s["result"]) for s in page["shots"]][:2], [("home", 10, "SavedShot"), ("home", 20, "Goal")])

    def test_a_match_failing_its_checks_is_skipped_and_the_season_still_saved(self):
        self.assertEqual(self.fetch(), [])
        self.assertIsNone(read_history_match(self.root, "understat:26002"))  # No lineup in the archive.
        self.assertIsNotNone(read_history(self.root, 2024))
        self.assertTrue(any("1 match pages, skipped understat:26002" in line for line in self.log))
        short = details_zip(events=[event(20, "goal", "home", "Home Scorer", "1 - 0")])  # 1-0 for a 2-1 result.
        self.assertEqual(self.fetch(details=short), [])
        self.assertTrue(any("0 match pages" in line for line in self.log))

    def test_a_goal_without_a_score_did_not_count(self):
        events = [event(20, "goal", "home", "Home Scorer", "1 - 0"), event(40, "goal", "away", "Away Striker", ""),
                  event(55, "goal", "away", "Away Defender", "2 - 0"), event(80, "goal", "away", "Away Striker", "2 - 1")]
        self.fetch(details=details_zip(events=events))
        goals = [(e["minute"], e["player"]) for e in read_history_match(self.root, "understat:26001")["events"] if "goal" in e["kind"]]
        self.assertEqual(goals, [("20'", "Home Scorer"), ("55'", "Away Defender"), ("80'", "Away Striker")])

    def test_without_an_event_list_goals_come_from_shots(self):
        self.fetch(details=details_zip(events=[]))
        page = read_history_match(self.root, "understat:26001")
        self.assertEqual(page["events_origin"], "shots")
        self.assertEqual([(e["minute"], e["kind"], e["side"], e["other"]) for e in page["events"] if "goal" in e["kind"]],
                         [("20'", "penalty_goal", "home", None), ("55'", "own_goal", "home", None), ("80'", "goal", "away", "Away Mid")])
        self.assertNotIn("yellow_card", {e["kind"] for e in page["events"]})  # Cards need the event list.

    def test_zip_members_are_bounded_and_required(self):
        with patch("football_intelligence.xgtables_data.MAX_MEMBER_BYTES", 100):
            self.assertEqual(self.fetch(), [2024])
        self.assertFalse(history_path(self.root, 2024).exists())
        import io
        import zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("README.txt", "no events here")
        self.assertEqual(self.fetch(details=buffer.getvalue()), [2024])
        self.assertTrue(any("KeyError" in line for line in self.log))

    def test_source_serves_pages_with_crests_and_rejects_bad_ids(self):
        self.fetch()
        write_espn(self.root)  # ESPN clubs saved for 2024 give the crests, matched by name.
        page = self.source.match("understat:26001").data
        self.assertEqual((page["home"]["logo"], page["away"]["logo"]),
                         ("https://a.espncdn.com/i/teamlogos/soccer/500/331.png", "https://a.espncdn.com/i/teamlogos/soccer/500/359.png"))
        self.assertEqual(self.source.match("understat:26002").error_code, "missing_data")
        self.assertIn("fetch_history.py", self.source.match("understat:26002").error)
        for bad in ("understat:../season-2024", "understat:", "understat:1/2"):
            self.assertEqual(self.source.match(bad).error_code, "invalid_match")
        with self.assertRaises(ValueError):
            history_match_path(self.root, "understat:../../x")


class LabelTests(unittest.TestCase):
    def test_xa_label_tells_unavailable_from_partial(self):
        live = player_totals(live_data(2026)["players"])
        self.assertEqual((live["xA"], live["xA_available"], xA_label(live)), (None, False, "xA (not available)"))
        self.assertEqual(xA_label({"xA_available": True, "xA_complete": False}), "xA (partial)")
        self.assertEqual(xA_label({"xA_available": True, "xA_complete": True}), "xA")


if __name__ == "__main__":
    unittest.main()
