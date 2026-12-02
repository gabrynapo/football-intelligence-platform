"""Synthetic xGTables CSVs and catalogues shaped like the public downloads; no real data or network."""
from datetime import datetime, timezone

from football_intelligence.xgtables_data import normalize_season
from understat_fixtures import NOW

STANDINGS_HEADER = ("rank,club_id,club,played,won,drawn,lost,goals_for,goals_against,goal_difference,points,"
                    "xg,xga,xgd,xpts,scope,standings_source,xg_source,form_last5,xgd_last10")
FIXTURES_HEADER = ("fixture_id,date,kickoff_utc,phase,stage_id,stage,state_id,status,home_id,home,away_id,away,"
                   "home_goals,away_goals,home_xg,away_xg,home_xpts,away_xpts,source")
PLAYERS_HEADER = ("player_id,player,club_id,club,clubs_ids,clubs,appearances,minutes,goals,assists,shots,xg,"
                  "xg_per_90,scope,source")
HISTORY_HEADER = ("provider,competition,season,fixture_id,understat_id,date,home,away,score,home_xg,away_xg,"
                  "home_published_xg,away_published_xg,home_win_probability,draw_probability,away_win_probability,"
                  "totals_unreliable,xg_note,result_note")


def standings_csv():
    return "\n".join([STANDINGS_HEADER,
                      '1,78,Brighton & Hove Albion,1,1,0,0,2,0,2,3,1.7,0.5,1.2,2.3,domestic_league,Sportmonks,Sportmonks,W,"[1.2]"',
                      '2,19,Arsenal,1,0,0,1,0,2,-2,0,0.5,1.7,-1.2,0.4,domestic_league,Sportmonks,Sportmonks,L,"[-1.2]"']) + "\n"


def fixture_row(fixture_id, kickoff, status, home, away, goals=("", ""), xg=("", "")):
    names = {78: "Brighton & Hove Albion", 19: "Arsenal", 18: "Chelsea"}
    return (f"{fixture_id},{kickoff[:10]},{kickoff},league,1,League,5,{status},{home},{names[home]},{away},{names[away]},"
            f"{goals[0]},{goals[1]},{xg[0]},{xg[1]},,,Sportmonks")


def fixtures_csv(*extra):
    return "\n".join([FIXTURES_HEADER,
                      fixture_row(1001, "2026-08-23T14:00:00Z", "full_time", 78, 19, (2, 0), (1.7, 0.5)),
                      fixture_row(1002, "2026-08-24T14:00:00Z", "full_time", 19, 18, (1, 1), (0.9, 1.1)),  # Not Brighton.
                      *extra]) + "\n"


def players_csv():
    return "\n".join([PLAYERS_HEADER,
                      "42,Current Albion,78,Brighton & Hove Albion,78,Brighton & Hove Albion,1,90,2,1,4,1.7,1.7,domestic_league,Sportmonks",
                      "7,Other Player,19,Arsenal,19,Arsenal,1,90,0,0,1,0.5,0.5,domestic_league,Sportmonks"]) + "\n"


def live_data(season, root=None):
    """A loader for UnderstatSource: the synthetic CSVs, normalised at the shared test clock."""
    return normalize_season(standings_csv(), fixtures_csv(), players_csv(), season,
                            datetime.fromtimestamp(NOW, timezone.utc))


def catalog(season=2026):
    base = f"/data/v1/epl/{season}"
    return {"schema_version": 1, "competitions": [{"slug": "epl", "seasons": [
        {"year": season, "standings_csv": f"{base}/standings.csv", "fixtures_csv": f"{base}/fixtures.csv",
         "players_csv": f"{base}/players.csv"}]}]}


def history_catalog(*seasons):
    return {"provider": "Understat", "seasons": [
        {"league": "epl", "season": s, "downloads": {
            **{f"{kind}.csv": f"epl/{s}/{kind}.csv" for kind in ("fixtures", "players", "standings", "appearances", "shots")},
            "details.zip": f"epl/{s}/details.zip"}}
        for s in seasons]}


def history_files(season=2024, **overrides):
    """Catalogue plus every archive download of one season, as FakeSession files (details.zip as bytes)."""
    files = {"/history/index.json": history_catalog(season),
             f"/history/epl/{season}/fixtures.csv": history_csv(),
             f"/history/epl/{season}/players.csv": history_players_csv(),
             f"/history/epl/{season}/standings.csv": history_standings_csv(),
             f"/history/epl/{season}/appearances.csv": appearances_csv(),
             f"/history/epl/{season}/shots.csv": shots_csv(),
             f"/history/epl/{season}/details.zip": details_zip()}
    for kind, value in overrides.items():
        files[f"/history/epl/{season}/{'details.zip' if kind == 'details' else kind + '.csv'}"] = value
    return files


def csv_text(rows):
    import pandas as pd
    return pd.DataFrame(rows).to_csv(index=False)


def appearance(side, player, position, order, minutes=90, roster=0, roster_in=0, roster_out=0, **stats):
    return {"provider": "Understat", "competition": "epl", "season": 2024, "fixture_id": 1, "understat_id": 26001,
            "player_id": 7000 + roster, "team_id": 220 if side == "h" else 83, "side": side, "player": player,
            "position": position, "minutes": minutes, "goals": stats.get("goals", 0), "own_goals": stats.get("own_goals", 0),
            "shots": stats.get("shots", 0), "key_passes": 0, "assists": stats.get("assists", 0), "xg": stats.get("xg", 0.0),
            "xa": stats.get("xa", 0.0), "xg_chain": 0.0, "xg_buildup": 0.0, "yellow": stats.get("yellow", 0), "red": 0,
            "roster_id": roster, "roster_in": roster_in, "roster_out": roster_out, "position_order": order}


def appearances_csv():
    """Match 26001 (Brighton 2-1 Arsenal) only: Brighton in a 4-2-3-1 with one substitution missing from the
    events, Arsenal in a 4-3-3. Match 26002 has no lineup, so its page is skipped."""
    home = [("Home Keeper", "GK", 1), ("Home Right", "DR", 2), ("Home Centre One", "DC", 3), ("Home Centre Two", "DC", 3),
            ("Home Left", "DL", 4), ("Home Holder One", "DMC", 7), ("Home Holder Two", "DMC", 7), ("Home Wide Right", "AMR", 11),
            ("Home Ten", "AMC", 12), ("Home Wide Left", "AML", 13), ("Home Scorer", "FW", 15)]
    away = [("Away Keeper", "GK", 1), ("Away Right", "DR", 2), ("Away Defender", "DC", 3), ("Away Centre", "DC", 3),
            ("Away Left", "DL", 4), ("Away Mid", "MC", 8), ("Away Mid Two", "MC", 8), ("Away Mid Three", "MC", 8),
            ("Away Wing Right", "FWR", 14), ("Away Striker", "FW", 15), ("Away Wing Left", "FWL", 16)]
    rows = []
    for index, (name, position, order) in enumerate(home, 1):
        extra = {"goals": 1, "shots": 2, "xg": 0.85} if name == "Home Scorer" else {}
        if name == "Home Ten":  # Replaced at 70'; the archive's events do not list this substitution.
            rows.append(appearance("h", name, position, order, minutes=70, roster=index, roster_in=99))
        else:
            rows.append(appearance("h", name, position, order, roster=index, **extra))
    rows.append(appearance("h", "Home Sub", "Sub", 17, minutes=20, roster=99, roster_out=9))
    for index, (name, position, order) in enumerate(away, 21):
        extra = ({"goals": 1, "shots": 1, "xg": 0.4} if name == "Away Striker" else
                 {"own_goals": 1, "yellow": 1} if name == "Away Defender" else {})
        rows.append(appearance("a", name, position, order, roster=index, **extra))
    return csv_text(rows)


def shots_csv():
    def shot(side, minute, player, result, x, y, xg, situation="OpenPlay", assist=""):
        return {"provider": "Understat", "competition": "epl", "season": 2024, "fixture_id": 1, "understat_id": 26001,
                "shot_id": minute, "side": side, "minute": minute, "player_id": 1, "player": player, "result": result,
                "x": x, "y": y, "understat_xg": xg, "situation": situation, "shot_type": "RightFoot",
                "assisted_by": assist, "last_action": "Pass"}
    return csv_text([shot("h", 10, "Home Wide Left", "SavedShot", 0.85, 0.4, 0.07),
                     shot("h", 20, "Home Scorer", "Goal", 0.885, 0.5, 0.76, situation="Penalty"),
                     shot("a", 55, "Away Defender", "OwnGoal", 0.05, 0.5, 0.0),
                     shot("a", 80, "Away Striker", "Goal", 0.9, 0.55, 0.4, assist="Away Mid")])


def details_zip(events=None):
    """details.zip with match events and statistics for 26001, built in memory."""
    import io
    import zipfile

    def event(minute, kind, side, player, score="", off="", off_id="", card=""):
        return {"provider": "Understat", "competition": "epl", "season": 2024, "fixture_id": 1, "understat_id": 26001,
                "minute": minute, "event_type": kind, "team_side": side, "player": player, "player_id": 1,
                "player_off": off, "player_off_id": off_id, "card_type": card, "score": score}
    events = events if events is not None else [
        event(20, "goal", "home", "Home Scorer", "1 - 0"),
        event(30, "card", "away", "Away Defender", card="yellow"),
        event(55, "goal", "away", "Away Defender", "2 - 0"),  # Own goal: listed for the scorer's own side.
        event(80, "goal", "away", "Away Striker", "2 - 1")]
    statistics = [{"provider": "Understat", "competition": "epl", "season": 2024, "fixture_id": 1, "understat_id": 26001,
                   "home_team_id": 220, "away_team_id": 83, "home_shots": 2, "away_shots": 1, "home_shots_on_target": 2,
                   "away_shots_on_target": 1, "home_deep": 6, "away_deep": 3, "home_ppda": 8.5, "away_ppda": 12.25}]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", "Synthetic archive")
        archive.writestr("match-events.csv", csv_text(events) if events else
                         "provider,competition,season,fixture_id,understat_id,minute,event_type,team_side,player,player_id,"
                         "player_off,player_off_id,card_type,score\n")
        archive.writestr("match-statistics.csv", csv_text(statistics))
    return buffer.getvalue()


HISTORY_PLAYERS_HEADER = ("provider,competition,season,player_id,player,club,position,appearances,minutes,goals,assists,"
                          "shots,xg,xa,non_penalty_goals,npxg,key_passes,xg_chain,xg_buildup,yellow_cards,red_cards")
HISTORY_STANDINGS_HEADER = ("provider,competition,season,club,played,won,drawn,lost,gf,ga,points,xg,xga,xpts,npxg,npxga,"
                            "deep,deep_allowed,ppda,ppda_allowed")


def history_players_csv():
    return "\n".join([HISTORY_PLAYERS_HEADER,
                      "Understat,epl,2024,501,Archive Albion,Brighton,F S,10,900,5,3,20,4.5,1.5,4,3.74,12,7.2,2.7,1,0",
                      'Understat,epl,2024,502,Loan Player,"Arsenal,Brighton",M,5,0,0,0,0,0,0,0,0,0,0,0,0,0',
                      "Understat,epl,2024,503,Other Player,Arsenal,D,10,900,1,1,5,1.0,0.5,1,1.0,3,2.0,1.0,2,0"]) + "\n"


def history_standings_csv():
    """File order Arsenal, Brighton, Chelsea; positions must follow points, then goal difference."""
    return "\n".join([HISTORY_STANDINGS_HEADER,
                      "Understat,epl,2024,Arsenal,38,18,8,12,60,50,62,60.0,45.0,58.0,55.0,40.0,300,200,10.0,12.0",
                      "Understat,epl,2024,Brighton,38,18,8,12,72,53,62,77.72,50.15,70.86,73.16,43.98,362,231,8.93,15.01",
                      "Understat,epl,2024,Chelsea,38,21,7,10,70,40,70,68.0,42.0,66.0,64.0,39.0,330,210,9.5,13.0"]) + "\n"


def history_csv():
    """Two Brighton matches matching the ESPN 2024 fixtures (17 and 24 August) and one without Brighton."""
    return "\n".join([HISTORY_HEADER,
                      "Understat,epl,2024,1,26001,2024-08-17,Brighton,Arsenal,2-1,1.85,0.75,1.85,0.75,0.6,0.2,0.2,false,,",
                      "Understat,epl,2024,2,26002,2024-08-24,Chelsea,Brighton,0-0,0.40,0.90,0.40,0.90,0.3,0.3,0.4,false,,",
                      "Understat,epl,2024,3,26003,2024-08-24,Arsenal,Everton,3-0,2.10,0.30,2.10,0.30,0.8,0.1,0.1,false,,"]) + "\n"
