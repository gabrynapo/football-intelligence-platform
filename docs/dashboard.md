# Brighton dashboard

The Streamlit interface is entirely in English and runs on `127.0.0.1:8501`.
Completed seasons come from the Understat archive published by xGTables, saved by
`scripts/fetch_history.py`, or from local Understat CSV exports, which take precedence
file by file when present. The current season is a cached live snapshot of xGTables'
public CSV downloads (Sportmonks data). No API token is used by the dashboard.

Set `FOOTBALL_API_BASE_URL=http://127.0.0.1:8000` to read the same data through
the optional local FastAPI backend. Without it, Streamlit reads `UnderstatSource`
directly. Both modes follow the same data contract and cache layout. Keep the
backend on loopback because it does not provide public-user authentication.

## Interface

The sidebar selects a saved past season or the current season. The overview
shows results, xG, xGA, xPTS, player xA, PPDA and deep completions. The standings
table exposes every Understat team field, with Brighton highlighted; for archive
seasons the position follows points, goal difference and goals scored, because the
archive publishes none. The Players tab shows the Brighton player statistics,
including non-penalty values, xGChain, xGBuildup and per-90 values (derived from
minutes for archive seasons, as supplied for local exports). Archive seasons also
carry position, shots, key passes and cards. The on-screen table omits the source row, club list, provider player ID
and multi-club flag; the CSV export keeps every field. When a source supplies positions,
they appear next to the name as role names: Understat codes `GK`, `D`, `M` and `F`
become goalkeeper, defender, midfielder and forward. The bench code `S` is not shown; a
player with only `S` has no recorded role and the cell stays blank.

**Fields a source does not publish.** The 2026/27 source (Sportmonks via xGTables) has
no xA, non-penalty values, xGChain, xGBuildup, PPDA, deep completions, positions or
cards. Columns empty for every row are hidden from the team, standings and player tables
and listed in a "Not available for this season" caption; the CSV export keeps them
empty. The xA card reads "xA (not available)", distinct from "xA (partial)", which
still marks Understat seasons with combined transfer rows. League context lists those
metrics as not ranked. Nothing missing is ever shown as zero.

Fixtures carry match xG, shown from Brighton's side (xG for, xGA against) in the
fixture table. The home/away summary covers finished matches only;
its xG per match stays blank when any match on that side lacks xG, rather than
averaging a partial total. The next-opponent card shows the day and venue.

The league-context view ranks Brighton against every team in the selected season's
standings. Totals are divided by matches played, so a live season with unequal
fixtures stays comparable; PPDA is already a ratio and is ranked as supplied. Lower
values rank higher for xGA, deep completions allowed and PPDA. Equal values share a
rank, and a metric missing for Brighton is listed as not ranked instead of being
treated as zero. It works for historical CSV seasons and the live snapshot alike.

Player trends, below the season comparison, use the same saved seasons and never call
a provider. Historical CSVs have no player ID, so seasons are linked by player name; two
Brighton rows with the same name in one season stop the view instead of being merged.
Rows combining clubs are excluded and listed in the notes. A player appears when they
reach the chosen minimum minutes in at least two seasons. Missing seasons are empty
cells and break the player's line; they are never drawn as zero. Sportmonks and
Understat may spell a name differently, so a player can stay unlinked across the
2025/26–2026/27 boundary; a caption says so, and that a change in xG across it can
reflect the model rather than the player.

The season-comparison view charts team xG and player xA, goals versus xG, and
points versus xPTS. Team xG is taken from the standing export; it is never
replaced by a sum of player xG. Its table has an "xG model" column (Understat or
Sportmonks), and a caption names each model's seasons whenever the selection mixes
them: compare xG, xGA and expected points within one model. A season without xA has
no xA bar, rather than a hatched "partial" one.

Historical exports hold season aggregates. Fixture lists come from two places, so past
seasons also get the fixture table, cumulative points, goals, form and the home/away
summary:

- **Past seasons:** the Understat archive saved by `scripts/fetch_history.py`
  (`data/history/understat/season-<year>.json`), at day precision, with match xG. It is
  kept even when an older ESPN schedule for that season is on disk. Only a past season
  without the archive falls back to a saved ESPN schedule.
- **Current season:** ESPN's schedule saved by `scripts/fetch_matches.py`, with kickoff
  times. The live snapshot's match xG is copied onto the ESPN fixture played on the same
  day (or a neighbouring day when it is the only candidate) with Brighton on the same side;
  otherwise xG stays empty. Without ESPN files, the live snapshot's own fixtures are shown.

A match in progress is shown as "In play" and never counted as a result; a postponed
match is labelled "Postponed" and is never a result or the next fixture.

When the saved ESPN table (`standings-<season>.json`, current season only) shows more
Brighton matches than the live snapshot, the season's results record switches to
ESPN: points, position, points per match, goals and W/D/L in the overview, and ESPN's
table (with goal difference) at the top of the Standings tab. The source's table with
the advanced columns moves into an expander labelled with the number of matches it
covers. xG, xGA and expected points are never mixed with ESPN numbers: they stay the
source's, and a caption says how many matches they cover. When the source catches
up, its own record is used again. Season comparison and league context still use the
live snapshot. Past seasons also have a saved ESPN table, used only for crests: it never
replaces a completed season's record.

Club crests appear left of the club name in the standings tables and left of the
opponent in the fixture table. They are ESPN's public crest images
(`a.espncdn.com/i/teamlogos/soccer/500/<id>.png`), loaded by the viewer's browser, so
they need an internet connection; without one the cell is empty and the table still
works. Source rows carry names only, so each name is matched to an ESPN club saved
for the same season when all its words appear in one of that club's ESPN names, or the
reverse ("Tottenham" / "Tottenham Hotspur"); an ambiguous or unknown name gets no
crest. `scripts/fetch_matches.py` saves ESPN's final table for every past season (one
request each) for this purpose; all 180 Understat club-seasons from 2017/18 to 2025/26
match. Understat fixtures carry names only, so the fixture table and the Understat match
page use the same name match.

Each finished fixture has a Details link that opens a match page in a new browser tab.
The page follows the fixture's source.

**ESPN match pages** (`?match=espn:<id>`, current season) are read from
`data/matches/espn/match-<id>.json`. They show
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

**Understat match pages** (`?match=understat:<id>`, past seasons) are read from
`data/history/understat/matches/match-<id>.json`, written by `scripts/fetch_history.py`
from the archive's appearances, shots and `details.zip`. They use the same layout:

- **Header:** the date without a kickoff time, because Understat records none, with no
  venue, referee or attendance.
- **Timeline:** goals marked as penalty, own goal or goal (with the assist) from the
  matching shot. An own goal appears for the team it counted for: the scoring side
  follows the running score, not the archive's side field. Then cards and substitutions.
  Goals listed without a score did not count and are left out.
- **Statistics:** xG, shots, shots on target, deep completions and PPDA. For PPDA a lower
  value means more pressing.
- **Lineups:** the formation is derived from Understat's roles (`DR/DC/DL`, `DMC`,
  `AML/AMC/AMR`, `FW`…), for example 4-2-3-1. Wing-backs recorded as `DML`/`DMR` beside
  central midfielders join that line, giving 3-4-2-1 rather than 3-2-2-2-1. Hovering a
  player shows the role and xG. There are no shirt numbers, and the bench lists only the
  substitutes who came on.
- **Shots tab:** a shot map and a table of every shot, with minute, player, xG, outcome,
  situation, body part and assist. On the horizontal map the home side attacks right and
  the away side left, labelled on the pitch. Marker area follows xG, filled markers are
  goals and rings are other outcomes. Brighton is blue (`#1475E1`) and the opponent amber
  (`#C98A1A`), a pair checked with the dataviz palette validator; the table is the
  accessible view. Own goals are not drawn as shots.

**Gaps in the archive:**
- Some substitutions are missing from the archive's events. Their minute comes from
  minutes played and is marked as estimated.
- For 9 of the 342 saved matches there is no event list at all. Their goals are rebuilt
  from the shots and checked against the final score, cards are not available, and the
  page says so.
- A match whose lineups or goals fail these checks gets no page. In the 2 December 2026
  download none failed.

## Transfer rows and totals

The local filter retains a player when `team` contains `Brighton` as one of its
comma-separated clubs. A row such as `Arsenal,Brighton` is a combined season total,
not a Brighton-only split. It stays visible in the player table, with its clubs in
brackets after the name, and in exports with `multi_club=true`, but it is excluded
from Brighton-only player totals and charts.
The UI labels xA as partial and hatches comparison bars whenever such rows exist.
The xGTables season has no such rows: it splits a transferred player into one row per
club, so its Brighton rows are Brighton-only.

## Cache and refresh behaviour

Historical CSV and saved-archive reads never make a network request. A saved archive
file is validated again when read, so an edited file with invalid values shows the
invalid-data message instead of its numbers. The current-season
bundle is stored as `data/cache/xgtables/season-v2-<year>.json` for one hour; snapshots
saved by the former Understat adapter (`data/cache/understat/`) are never read. Manual
refresh observes a 60-second cooldown. A failed live request is cached for five minutes
and shows a fixed message (`live_unavailable`); the technical detail goes to the local
log only. If a previous snapshot exists it remains visible with a stale warning. A lock
in `.state/live/` prevents two local processes from refreshing the same season at once.
A refresh reads the xGTables catalogue (`/data/index.json`) and the three CSVs it lists,
at most four requests, with timeouts and no automatic retries. A web page or a CSV with
a changed schema is rejected rather than read.

## Checks

Run:

```powershell
.venv\Scripts\python.exe scripts\check_live.py
.venv\Scripts\python.exe scripts\fetch_history.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The test suite uses synthetic data and never calls a provider. The live check writes
only to the ignored local cache; the history download writes only under `data/history/`.
