"""Offline Streamlit tests for local CSV seasons and live xGTables snapshots."""

from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))

from football_intelligence.understat_data import UnderstatSource
from understat_view import last_five_card, stat_card, value_line
from squad_view import position_label
from match_view import formation_lines, short_name
from understat_fixtures import NOW, write_season
from xgtables_fixtures import live_data
from espn_fixtures import write_espn, write_espn_standings

CREST = "https://a.espncdn.com/i/teamlogos/soccer/500/{}.png"
from metric_labels import PLAYER_LABELS, TEAM_LABELS


class DashboardUITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        write_season(self.tmp.name, 2024)
        write_season(self.tmp.name, 2023, transfers=False)
        self.loader = Mock(side_effect=live_data)
        self.source = UnderstatSource(self.tmp.name, clock=lambda: NOW, live_loader=self.loader)
        self.provider_patch = patch("football_intelligence.understat_data.UnderstatSource", return_value=self.source)
        self.provider_patch.start()
        self.addCleanup(self.provider_patch.stop)
        self.environment = patch.dict(os.environ, {"FOOTBALL_API_BASE_URL": ""})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def app(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=20).run()

    def test_current_season_and_historical_totals_without_match_details(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertEqual([tab.label for tab in app.tabs],
                         ["Overview", "Matches", "Standings", "League context", "Season comparison", "Players"])
        self.assertEqual(app.metric[0].value, "3")
        # The live source publishes no xA: "not available", never a partial or zero value.
        self.assertTrue(any(m.label == "xA (not available)" and m.value == "—" for m in app.metric))
        self.assertFalse(any(m.label == "xA (partial)" for m in app.metric))
        app.sidebar.selectbox[0].select(2024).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "62")
        self.assertTrue(any(m.label == "Players" and m.value == "3" for m in app.metric))
        self.assertTrue(any(m.label == "xA (partial)" and m.value == "5.50" for m in app.metric))
        self.assertTrue(any("season totals" in msg.value for msg in app.info))
        self.assertEqual(self.loader.call_count, 1)

    def test_player_filters_profile_and_all_csv_columns(self):
        app = self.app()
        app.sidebar.selectbox[0].select(2024).run()
        tables = [element.value for element in app.dataframe]
        player_table = next(frame for frame in tables if "Apps" in frame.columns)
        self.assertTrue(set(PLAYER_LABELS[field] for field in ("xGChain90", "NPxG90xA90", "NPG")).issubset(player_table.columns))
        self.assertFalse(set(PLAYER_LABELS[field] for field in ("number", "team", "player_id", "multi_club")) & set(player_table.columns))
        self.assertEqual(len(player_table), 3)
        self.assertIn("Transfer Player (Arsenal, Brighton)", player_table["Player"].tolist())
        app.checkbox(key="player_transfers_2024").uncheck().run()
        player_table = next(e.value for e in app.dataframe if "Apps" in e.value.columns)
        self.assertEqual(len(player_table), 2)
        app.text_input(key="player_search_2024").input("Another").run()
        self.assertFalse(app.exception)
        self.assertTrue(any(item.value == "Another Albion" for item in app.subheader))
        app.text_input(key="player_search_2024").input("No such player").run()
        self.assertTrue(any("No players match" in item.value for item in app.info))
        self.assertEqual(self.loader.call_count, 1)

    def test_comparison_all_seasons_and_advanced_team_columns(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertEqual(app.multiselect[0].value, [2023, 2024, 2026])
        tables = [element.value for element in app.dataframe]
        live_team = next(frame for frame in tables if "xPTS" not in frame.columns and "Expected points" in frame.columns
                         and "Season" not in frame.columns and len(frame) == 1)
        self.assertNotIn("PPDA allowed", live_team.columns)  # Not published live: hidden, and said so.
        self.assertTrue(any("Not available for this season" in c.value and "PPDA" in c.value for c in app.caption))
        comparison = next(frame for frame in tables if "Season" in frame.columns)
        self.assertEqual(list(comparison["xA complete"]), [True, False, False])
        self.assertEqual(list(comparison["xA available"]), [True, True, False])
        self.assertEqual(list(comparison["xG model"]), ["Understat", "Understat", "Sportmonks"])
        self.assertTrue(any("compare xG, xGA and expected points within the same model" in c.value for c in app.caption))
        app.sidebar.selectbox[0].select(2024).run()
        team_table = next(e.value for e in app.dataframe if "PPDA allowed" in e.value.columns and "Season" not in e.value.columns)
        self.assertTrue(set(TEAM_LABELS.values()).issubset(team_table.columns))
        app.multiselect[0].set_value([2023]).run()
        comparison = next(e.value for e in app.dataframe if "Season" in e.value.columns)
        self.assertEqual(comparison["Season"].tolist(), ["2023/24"])
        self.assertEqual(self.loader.call_count, 1)

    def test_current_failure_preserves_access_to_history(self):
        self.loader.side_effect = ConnectionError()
        app = self.app()
        self.assertFalse(app.exception)
        self.assertTrue(any("xGTables could not load" in msg.value for msg in app.warning))
        self.assertTrue(app.multiselect[0].options)
        app.sidebar.selectbox[0].select(2023).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "62")
        self.assertTrue(any(m.label == "Players" and m.value == "2" for m in app.metric))

    def test_fastapi_mode_uses_the_same_season_contract(self):
        with patch.dict(os.environ, {"FOOTBALL_API_BASE_URL": "http://127.0.0.1:8000"}), \
                patch("football_intelligence.dashboard_client.ApiDashboardSource", return_value=self.source) as remote:
            app = self.app()
        self.assertFalse(app.exception)
        remote.assert_called_once_with("http://127.0.0.1:8000")
        self.assertEqual(app.metric[0].value, "3")

    def test_league_context_ranks_brighton_against_every_team(self):
        app = self.app()
        app.sidebar.selectbox[0].select(2024).run()
        self.assertFalse(app.exception)
        ranks = next(e.value for e in app.dataframe if "Percentile" in e.value.columns)
        self.assertEqual(len(ranks), 8)
        # The synthetic Arsenal row equals Brighton's, so every metric is a shared first place.
        self.assertEqual(set(ranks["Rank"]), {"1st of 2"})
        self.assertAlmostEqual(ranks.loc[ranks["Metric"] == "Points per match", "Brighton"].item(), 62 / 38)
        self.assertTrue(any("Brighton against the league" in item.value for item in app.subheader))
        self.assertEqual(self.loader.call_count, 1)

    def test_player_trends_link_seasons_and_leave_gaps_empty(self):
        app = self.app()
        self.assertFalse(app.exception)
        trends = next(e.value for e in app.dataframe if "2023/24" in e.value.columns and "Player" in e.value.columns)
        self.assertEqual(trends["Player"].tolist(), ["Another Albion", "Test Albion"])  # Equal minutes: by name.
        self.assertEqual(list(trends.columns), ["Player", "2023/24", "2024/25", "2026/27"])
        self.assertEqual(trends["2024/25"].tolist(), [0.43, 0.43])
        self.assertTrue(trends["2026/27"].isna().all())  # Not at Brighton in the live season: empty, never zero.
        app.number_input(key="trend_minutes").set_value(1000).run()
        self.assertTrue(any("No player reaches" in item.value for item in app.info))
        self.assertEqual(self.loader.call_count, 1)

    def test_matches_tab_shows_match_xg_and_home_away_split(self):
        app = self.app()
        self.assertFalse(app.exception)
        fixtures = next(e.value for e in app.dataframe if "BHA score" in e.value.columns)
        self.assertEqual(fixtures[["xG", "xGA"]].values.tolist(), [[1.7, 0.5]])
        split = next(e.value for e in app.dataframe if "xG / match" in e.value.columns and "Venue" in e.value.columns)
        self.assertEqual(split["Venue"].tolist(), ["Home", "Away"])
        self.assertEqual(split["Played"].tolist(), [1, 0])
        self.assertEqual(split.loc[0, "xG / match"], 1.7)
        self.assertTrue(pd.isna(split.loc[1, "xG / match"]))  # No away match yet: unknown, not zero.

    def test_past_season_fixtures_link_to_match_pages(self):
        write_espn(Path(self.tmp.name))
        app = self.app()
        app.sidebar.selectbox[0].select(2024).run()
        self.assertFalse(app.exception)
        fixtures = next(e.value for e in app.dataframe if "BHA score" in e.value.columns)
        self.assertEqual(fixtures["BHA score"].tolist(), ["2–1", "0–0"])
        self.assertEqual(fixtures["Details"].tolist(), ["?match=espn:900", "?match=espn:901"])
        self.assertEqual(list(fixtures.columns[1:3]), ["Logo", "Opponent"])  # Crest left of the opponent.
        self.assertEqual(fixtures["Logo"].tolist(), [CREST.format(359), CREST.format(363)])
        standings = next(e.value for e in app.dataframe if "Team" in e.value.columns and len(e.value) > 1)
        self.assertEqual(list(standings.columns[1:3]), ["Logo", "Team"])
        self.assertEqual(standings["Logo"].tolist(), [CREST.format(331), CREST.format(359)])

    def test_newer_espn_results_fill_overview_and_standings(self):
        write_espn_standings(Path(self.tmp.name), brighton_played=3)
        app = self.app()
        self.assertFalse(app.exception)
        cards = {m.label: m.value for m in app.metric}
        self.assertEqual((cards["Points earned"], cards["Position"], cards["Goals for"]), ("7", "1", "5"))
        self.assertEqual(cards["Expected goals · xG"], "1.70")  # Still the live source's, labelled as such.
        self.assertTrue(any("Expected metrics: xGTables (Sportmonks) after 1 matches" in c.value for c in app.caption))
        table = next(e.value for e in app.dataframe if "GD" in e.value.columns)
        self.assertEqual(table["Points"].tolist(), [7, 3])
        self.assertEqual(table["Logo"].tolist(), [CREST.format(331), CREST.format(359)])
        self.assertEqual(table["GD"].tolist(), [4, -2])

    def test_match_page_opens_from_the_link_and_escapes_names(self):
        write_espn(Path(self.tmp.name))
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=20)
        app.query_params["match"] = "espn:900"
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual([tab.label for tab in app.tabs], ["Summary", "Statistics", "Lineups"])
        page = " ".join(m.value for m in app.markdown)
        self.assertIn('class="pitch"', page)
        self.assertIn(f'<img class="crest-badge" src="{CREST.format(331)}" alt="">', page)
        self.assertIn(f'<img class="crest-badge" src="{CREST.format(359)}" alt="">', page)
        self.assertIn("Brighton &amp; Hove Albion · 4-2-3-1", page)
        self.assertIn("↑ 65&#x27; for &lt;b&gt;Scorer&lt;/b&gt;", page)  # Bench: who came on, when, for whom.
        self.assertIn("2 – 1", page)
        self.assertIn("Half time 1 – 0", page)
        self.assertIn("&lt;b&gt;Scorer&lt;/b&gt;", page)
        self.assertNotIn("<b>Scorer</b>", page)  # ESPN names are text, never markup.
        app.query_params["match"] = "espn:999"
        app.run()
        self.assertTrue(any("not been downloaded" in e.value for e in app.error))
        self.loader.assert_not_called()

    def test_archive_match_page_has_shots_and_a_date_without_kickoff_time(self):
        from football_intelligence.xgtables_data import fetch_history
        from test_xgtables import CLOCK, FakeSession
        from xgtables_fixtures import history_files
        fetch_history(Path(self.tmp.name), [2024], session=FakeSession(history_files(2024)), now=CLOCK, log=lambda m: None)
        app = self.app()
        app.sidebar.selectbox[0].select(2024).run()
        fixtures = next(e.value for e in app.dataframe if "BHA score" in e.value.columns)
        self.assertEqual(fixtures["Details"].tolist(), ["?match=understat:26001", "?match=understat:26002"])
        from streamlit.testing.v1 import AppTest
        page = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=20)
        page.query_params["match"] = "understat:26001"
        page.run()
        self.assertFalse(page.exception)
        self.assertEqual([tab.label for tab in page.tabs], ["Summary", "Statistics", "Lineups", "Shots"])
        markup = " ".join(m.value for m in page.markdown)
        self.assertIn("Sat 17/08/2024", markup)
        self.assertNotIn("(Rome)", markup)  # Understat has no kickoff time: none is invented.
        self.assertIn("Brighton · 4-2-3-1", markup)
        shots = next(e.value for e in page.dataframe if "Outcome" in e.value.columns)
        self.assertEqual(shots["Outcome"].tolist(), ["Saved", "Goal", "Own goal", "Goal"])
        self.assertTrue(any("Source: Understat via xGTables" in c.value for c in page.caption))
        self.loader.assert_called_once()  # The dashboard's live season only; the match page reads disk.

    def test_formation_lines_follow_the_formation_from_left_to_right(self):
        def lineup(*codes):
            return [{"position": code, "name": code} for code in codes]
        shape = lambda codes, formation: [[p["position"] for p in line] for line in formation_lines(lineup(*codes), formation)]
        # Real ESPN codes: LM/RM are the holding pair in a 4-2-3-1 and wing-backs in a 3-4-2-1.
        self.assertEqual(shape(("G", "CD-L", "CD-R", "LB", "RB", "AM", "LM", "RM", "F", "AM-L", "AM-R"), "4-2-3-1"),
                         [["G"], ["LB", "CD-L", "CD-R", "RB"], ["LM", "RM"], ["AM-L", "AM", "AM-R"], ["F"]])
        self.assertEqual(shape(("G", "CD", "CD-L", "CD-R", "CM-L", "CM-R", "LM", "RM", "F", "CF-L", "CF-R"), "3-4-2-1"),
                         [["G"], ["CD-L", "CD", "CD-R"], ["LM", "CM-L", "CM-R", "RM"], ["CF-L", "CF-R"], ["F"]])
        # Missing formation: one line per depth level, never a crash.
        self.assertEqual(shape(("G", "CD-R", "CD-L", "F"), None), [["G"], ["CD-L", "CD-R"], ["F"]])
        self.assertEqual([short_name(n) for n in ("Jan Paul van Hecke", "Maxim De Cuyper", "Kaoru Mitoma", "Igor")],
                         ["van Hecke", "De Cuyper", "Mitoma", "Igor"])

    def test_live_player_table_hides_fields_the_source_does_not_publish(self):
        app = self.app()
        self.assertFalse(app.exception)
        player_table = next(e.value for e in app.dataframe if "Apps" in e.value.columns)
        self.assertEqual(list(player_table.columns[:2]), ["Player", "Apps"])  # No position column without positions.
        self.assertEqual(player_table[["Minutes", "Shots", "xG", "xG / 90"]].values.tolist(), [[90, 4, 1.7, 1.7]])
        self.assertFalse({"xA", "xGChain", "Non-penalty xG", "Position"} & set(player_table.columns))
        self.assertTrue(any(c.value.startswith("Not available for this season:") and "xA" in c.value and "xGChain" in c.value
                            for c in app.caption))
        self.assertTrue(any(m.label == "xA (not available)" for m in app.metric))

    def test_position_codes_become_role_names(self):
        for code, label in (("M S", "Midfielder"), ("F S", "Forward"), ("S", None),
                            ("D M", "Defender / Midfielder"), ("GK", "Goalkeeper"), ("X", "X"), (None, None), ("", None)):
            with self.subTest(code=code):
                self.assertEqual(position_label(code), label)

    def test_overview_cards_share_one_layout_with_details_inside(self):
        app = self.app()
        self.assertFalse(app.exception)
        cards = [m.value for m in app.markdown if 'class="stat-card"' in m.value]
        self.assertEqual(len(cards), 3)
        self.assertIn("vs Arsenal · Home · Sun 23/08/2026", cards[0])
        self.assertIn("No fixture scheduled", cards[2])
        self.assertIn("&lt;b&gt;", stat_card("Next opponent", value_line("<b>"), "x"))  # Names are escaped.

    def test_last_five_card_uses_a_coloured_badge_for_each_result(self):
        markup = last_five_card([
            {"result": "W"}, {"result": "D"}, {"result": "L"},
            {"result": "W"}, {"result": "D"},
        ])
        self.assertIn('form-badge form-badge-W', markup)
        self.assertIn('form-badge form-badge-D', markup)
        self.assertIn('form-badge form-badge-L', markup)
        self.assertIn('title="Win"', markup)
        self.assertIn('title="Draw"', markup)
        self.assertIn('title="Loss"', markup)


if __name__ == "__main__":
    unittest.main()
