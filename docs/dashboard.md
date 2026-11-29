# Brighton dashboard

The Streamlit interface is entirely in English and runs on `127.0.0.1:8501`.
It uses local Understat CSV exports for completed seasons and a cached live
Understat snapshot, loaded through `soccerdata`, for the current season. No API
token is used by the dashboard.

Set `FOOTBALL_API_BASE_URL=http://127.0.0.1:8000` to read the same data through
the optional local FastAPI backend. Without it, Streamlit reads `UnderstatSource`
directly. Both modes follow the same data contract and cache layout. Keep the
backend on loopback because it does not provide public-user authentication.

## Interface

The sidebar selects a discovered local season or the current season. The overview
shows results, xG, xGA, xPTS, player xA, PPDA and deep completions. The standings
table exposes every field supplied by `pl-standings_YYYY-YYYY.csv`, with Brighton
highlighted. The Players tab shows the Brighton player statistics from
`pl-players_YYYY-YYYY.csv`, including non-penalty values, xGChain, xGBuildup and
per-90 values. The on-screen table omits the source row, club list, Understat player ID
and multi-club flag; the CSV export keeps every field. Live-season positions appear next
to the name as role names: Understat codes `GK`, `D`, `M` and `F` become goalkeeper,
defender, midfielder and forward. The bench code `S` is not shown; a player with
only `S` has no recorded role and the cell stays blank.

Live fixtures carry Understat's match xG, shown from Brighton's side (xG for, xGA
against) in the fixture table. The home/away summary covers finished matches only;
its xG per match stays blank when any match on that side lacks xG, rather than
averaging a partial total. The next-opponent card shows the day and venue.

The league-context view ranks Brighton against every team in the selected season's
standings. Totals are divided by matches played, so a live season with unequal
fixtures stays comparable; PPDA is already a ratio and is ranked as supplied. Lower
values rank higher for xGA, deep completions allowed and PPDA. Equal values share a
rank, and a metric missing for Brighton is listed as not ranked instead of being
treated as zero. It works for historical CSV seasons and the live snapshot alike.

Player trends, below the season comparison, use the same saved seasons and never call
Understat. Historical CSVs have no player ID, so seasons are linked by player name; two
Brighton rows with the same name in one season stop the view instead of being merged.
Rows combining clubs are excluded and listed in the notes. A player appears when they
reach the chosen minimum minutes in at least two seasons. Missing seasons are empty
cells and break the player's line; they are never drawn as zero.

The season-comparison view charts team xG and player xA, goals versus xG, and
points versus xPTS. Team xG is taken from the standing export; it is never
replaced by a sum of player xG.

Historical exports hold season aggregates. When `scripts/fetch_matches.py` has saved
ESPN fixtures for a season, they replace Understat's fixture list for that season, so
past seasons also get the fixture table, cumulative points, goals, form and the
home/away summary. For the current season, Understat's match xG is copied onto the
ESPN fixture played on the same day (or a neighbouring day when it is the only
candidate, because Understat dates have no timezone) with Brighton on the same side;
otherwise xG stays empty. A match in progress is shown as "In play" and never counted
as a result. Without ESPN files, a season keeps its previous behaviour: Understat
fixtures at day precision for the live season, an availability message for history.

When the saved ESPN table (`standings-<season>.json`, current season only) shows more
Brighton matches than the Understat snapshot, the season's results record switches to
ESPN: points, position, points per match, goals and W/D/L in the overview, and ESPN's
table (with goal difference) at the top of the Standings tab. Understat's table with
the advanced columns moves into an expander labelled with the number of matches it
covers. xG, xGA, expected points and xA are never mixed with ESPN numbers: they stay
Understat's, and a caption says how many matches they cover. When Understat catches
up, its own record is used again. Season comparison and league context still use the
Understat snapshot.

Club crests appear left of the club name in the standings tables and left of the
opponent in the fixture table. They are ESPN's public crest images
(`a.espncdn.com/i/teamlogos/soccer/500/<id>.png`), loaded by the viewer's browser, so
they need an internet connection; without one the cell is empty and the table still
works. Understat rows carry names only, so each name is matched to an ESPN club saved
for the same season when all its words appear in one of that club's ESPN names, or the
reverse ("Tottenham" / "Tottenham Hotspur"); an ambiguous or unknown name gets no
crest. All 120 club-seasons saved for 2021/22 to 2026/27 match.

Each finished ESPN fixture has a Details link (`?match=espn:<id>`) that opens a match
page in a new browser tab, read from `data/matches/espn/match-<id>.json`. It shows
the score and half-time score, kickoff in Rome time, venue, referee and attendance; a
timeline of goals, penalties, own goals, cards and substitutions; ESPN team
statistics as paired bars (Brighton blue, the opponent grey, home or away); and the
lineups on one vertical pitch, the home side in the lower half attacking up and the
away side mirrored above, followed by both benches.

ESPN position codes name formation slots rather than roles (`LM` is a holding
midfielder in a 4-2-3-1 and a wing-back in a 3-4-2-1), so the pitch does not place
players by code alone. Starters are ordered from goal to attack by a depth per code,
the formation string (for example 4-2-3-1) splits that order into lines, and each
line is ordered left to right (`LB`, `CD-L`, `CD-R`, `RB`). Across all 402 saved
lineups the drawn shape matches the stated formation. A missing or inconsistent
formation falls back to one line per depth level. Names from ESPN are always
escaped as text.

## Transfer rows and totals

The local filter retains a player when `team` contains `Brighton` as one of its
comma-separated clubs. A row such as `Arsenal,Brighton` is a combined season total,
not a Brighton-only split. It stays visible in the player table, with its clubs in
brackets after the name, and in exports with `multi_club=true`, but it is excluded
from Brighton-only player totals and charts.
The UI labels xA as partial and hatches comparison bars whenever such rows exist.

## Cache and refresh behaviour

Historical CSV reads never make a network request. The current-season bundle is
stored under `data/cache/understat/` for one hour. Manual refresh observes a
60-second cooldown. A failed live request is cached for five minutes; if a previous
snapshot exists it remains visible with a stale warning. A lock in
`.state/understat/` prevents two local processes from refreshing the same season
at once. The loader uses bounded requests, timeouts and no automatic retries.

## Checks

Run:

```powershell
.venv\Scripts\python.exe scripts\check_understat.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The test suite uses synthetic data and never calls Understat. The live check writes
only to the ignored local cache.
