# Football Intelligence Platform

A Brighton-focused Premier League analytics portfolio built with Python, Streamlit
and FastAPI. Past seasons use local **Understat** CSV exports; the current season uses
the public CSV downloads of **[xGTables](https://www.xgtables.io/sources/)**, whose
2026/27 data is provided by Sportmonks. The entire web interface is in English.

## Run the dashboard

Python 3.11+ is required. From the repository root:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m streamlit run app/streamlit_app.py
```

Open **http://127.0.0.1:8501**. No API token is required.
On Linux/macOS, use `.venv/bin/python` instead.

**Past seasons need no manual files.** `scripts/fetch_history.py` saves 2017/18 to
2025/26 from the Understat archive that xGTables publishes: Brighton's fixtures with
match xG, Brighton's player rows, the full league table and a page for every Brighton
match, under `data/history/understat/`. Local exports still work and take precedence, file by file:
put them in `data/` with names such as `pl-players_2021-2022.csv` and
`pl-standings_2021-2022.csv` (semicolon-separated; the season comes from the filename).
Either way, only player rows whose comma-separated club list contains Brighton are
retained, and league standings retain all teams. Every season with a saved archive file
or a local export appears in the season selector.

**2026/27 is fetched live from xGTables** (catalogue plus standings, fixtures and
players CSVs: four requests). The current season is determined using a July boundary
in Europe/Rome. Historical reads never call a provider. If the live source fails,
historical seasons remain usable; an older live snapshot is shown with a stale-data
warning when one is available.

**Two xG models.** Seasons up to 2025/26 use Understat's xG; 2026/27 uses Sportmonks'.
The dashboard labels the model in the season comparison and warns against comparing
across it. The live source publishes standings with xG, xGA and expected points,
fixtures with kickoff times and match xG, and per-player appearances, minutes, goals,
assists, shots and xG. It does not publish xA, non-penalty values, xGChain, xGBuildup,
PPDA, deep completions, positions or cards: for 2026/27 those fields are hidden and
listed as "not available", never shown as zero or as partial. Its player rows are split
by club, so a mid-season transfer never mixes another club's numbers into Brighton's.

## Dashboard

- **Overview:** points, position, goals, xG, xGA, xPTS, xA and all team metrics,
  including non-penalty xG, PPDA and deep completions.
- **Matches:** fixtures, results, per-match xG/xGA, a home/away summary, filters and a
  link to each match page. Completed matches also power cumulative points, form and
  cumulative xG/xGA charts; the overview shows the next opponent with date and venue.
- **Standings:** every team and every advanced field in the supplied standings CSVs,
  with Brighton highlighted.
- **League context:** Brighton's rank and percentile against every team on points,
  xPTS, xG, xGA, non-penalty xG difference, deep completions and PPDA, all per match;
  an xG/xGA map of the league and each team's points minus expected points.
- **Season comparison:** xG and xA totals, goals versus xG, points versus expected
  points, per-match averages and CSV export. Below it, player trends: a players-by-seasons
  heatmap for a chosen metric, one player's line across seasons and a CSV export.
- **Players:** Brighton season participants, appearances, minutes, goals, assists,
  non-penalty measures, xGChain, xGBuildup, all supplied per-90 columns, filters,
  profiles and CSV export. Live data also includes shots and the provider player ID.

Historical player and standings data are season aggregates. Fixtures, results and match
pages come from two sources: **past seasons** from the Understat archive
(`scripts/fetch_history.py`), **the current season** from **ESPN's public API**
(`scripts/fetch_matches.py`), because xGTables publishes only scores, xG and shot counts
for the season in progress. Without the download, a season shows an availability message
while all other season information remains accessible.

**Match pages:** each finished fixture in the Matches tab has a **Details** link that
opens the match in a new browser tab (`?match=<id>`).

- *Current season (ESPN, `espn:<id>`):* score and half-time, kickoff time, venue, referee
  and attendance, a goals/cards/substitutions timeline, team statistics (possession,
  shots, passes, corners, fouls…), both lineups on a pitch in ESPN's formation, with
  goals, cards and substitution minutes, and the benches. ESPN has no xG: xGTables' match
  xG is attached to the ESPN fixture played on the same day with Brighton on the same side.
- *Past seasons (Understat archive, `understat:<id>`):* the date (Understat records no
  kickoff time), goals with penalties, own goals and assists, cards and substitutions;
  team xG, shots, shots on target, deep completions and PPDA; both lineups on the pitch
  in the formation derived from Understat's roles, with each player's xG on hover; the
  substitutes who came on; and a **Shots** tab with a shot map (size = xG, filled =
  goal) and a table of every shot. No venue, referee, attendance, possession or shirt
  numbers. For 9 of the 342 matches the archive has no event list: their goals are
  rebuilt from the shots and checked against the final score, and cards are missing.
  Goals the archive lists without a score (not counted) are left out.

Some player rows combine clubs, such as `Arsenal,Brighton`. These rows remain visible
and flagged, but are excluded from Brighton-only player totals and charts. Affected
xA bars are hatched and labelled **partial**. Exact Brighton-only xA cannot be
reconstructed from these files alone. Team xG comes directly from the standings;
player xG is not substituted for it. Per-90 rates and overlapping xGChain/xGBuildup
contributions are never summed as team totals.

## Verify and extract

```powershell
.venv/Scripts/python.exe scripts/check_live.py
.venv/Scripts/python.exe scripts/extract_brighton.py
.venv/Scripts/python.exe scripts/fetch_history.py          # or: fetch_history.py 2024 2025 (about 1 min for all)
.venv/Scripts/python.exe scripts/fetch_matches.py          # or: fetch_matches.py 2026
.venv/Scripts/python.exe -m unittest discover -s tests -v
```

`fetch_matches.py` (no API key, one request per second, under `data/matches/espn/`):
for the current season it saves Brighton's fixtures, ESPN's league table and the detail
of every finished match (finished matches already saved are skipped, so re-running it
after a matchday only adds the new results); for 2017/18 to the last completed season it
saves only the final table, one request each, so that club names can be matched to ESPN
crests (all 180 club-seasons match). When the live snapshot is behind ESPN's current
table, points, position, goals and the Standings tab use the newer ESPN data, while xG,
xGA and expected points stay the live source's and state how many matches they cover;
past seasons' tables never do this. The dashboard never calls ESPN itself. ESPN's API is
public but unofficial: use the data for personal and study purposes.

`fetch_history.py` downloads, for 2017/18 to the last completed season by default, six
files per season from the xGTables archive (fixtures, players, standings, appearances,
shots and `details.zip`; one catalogue request plus six per season, one per second, about
35 MB in all; 7.5 MB saved). The zip is read in memory, only its event and statistics
members, each with a size limit. A season is saved only when every file downloads and the
fixtures, players and standings validate. It keeps Brighton's matches with their match xG
(matches flagged as unreliable keep their score but no xG), Brighton's player rows in the
local export schema (per-90 rates are derived from minutes; positions, shots, key passes
and cards are kept), all 20 teams, and one page per Brighton match in
`data/history/understat/matches/`. The archive has no league positions, so they follow
points, goal difference and goals scored; non-penalty xG difference is derived as
NPxG − NPxGA. A match page is written only when 11 starters with one goalkeeper are listed
per side and the goals add up to the final score; any other match keeps its fixture-list
row without a page, and the script reports it.

The first command verifies and caches the current season. The second creates
`data/processed/brighton-players_YYYY-YYYY.csv` for each local season, retaining
every source column and adding `multi_club`. Original files are not edited.

Verified on **13 October 2026**:

| Season | Brighton player rows | Rows combining clubs |
| --- | ---: | ---: |
| 2021/22 | 26 | 1 |
| 2022/23 | 29 | 1 |
| 2023/24 | 30 | 0 |
| 2024/25 | 32 | 2 |
| 2025/26 | 28 | 0 |
| 2026/27, live (Understat) | 23 | 0 |

On **2 December 2026**, after Understat had gone into maintenance, the live season was
switched to xGTables. Its 2026/27 snapshot supplied 20 teams, 24 Brighton players and
38 Brighton fixtures, 12 finished with match xG. The archive supplied, for every season
from 2017/18 to 2025/26, 20 teams and 38 Brighton fixtures with match xG (2019/20 ending on
26 July 2020); its Brighton player rows and combined-club rows for 2021/22 to 2025/26 equal
the counts in the table above. These are observations,
not hard-coded counts. Raw data, caches and processed exports are ignored by Git; CI
uses synthetic fixtures and does not call any provider.

## Optional FastAPI backend

Start the backend in one terminal:

```powershell
.venv/Scripts/python.exe -m uvicorn --app-dir src football_intelligence.web_api:app --host 127.0.0.1 --port 8000
```

Then start Streamlit in another:

```powershell
$env:FOOTBALL_API_BASE_URL = 'http://127.0.0.1:8000'
.venv/Scripts/python.exe -m streamlit run app/streamlit_app.py
```

API documentation: **http://127.0.0.1:8000/docs**. Restart a backend that was running
before this provider migration.

| Endpoint | Content |
| --- | --- |
| `GET /health` | Process health; no network request |
| `GET /api/v1/seasons` | Local catalogue and current season |
| `GET /api/v1/seasons/{season}/brighton/summary` | Season bundle, team metrics and player totals |
| `GET /api/v1/seasons/{season}/brighton/players` | Filtered Brighton participants |
| `GET /api/v1/seasons/{season}/standings` | All teams and advanced statistics |
| `GET /api/v1/seasons/{season}/matches` | Fixtures when match-level data exists |
| `GET /api/v1/brighton/comparison` | Local seasons plus the saved current snapshot |
| `GET /api/v1/brighton/player-history` | Brighton-only player rows per saved season, for trends |
| `GET /api/v1/matches/{match_id}` | One saved ESPN match page, e.g. `espn:740598` |
| `GET /api/v1/brighton/squad` | Compatibility alias for current-season participants |

Season routes accept `?refresh=true`. Responses retain the `data`, `fetched_at`,
`error`, `stale`, `error_code` envelope; a failed live load has `error_code`
`live_unavailable`. Keep this unauthenticated local backend bound to `127.0.0.1`.

The live bundle has a **one-hour cache**, a **60-second refresh cooldown** and a
**five-minute failure cache**, shared across Streamlit and FastAPI. A refresh reads
the xGTables catalogue and three CSVs (at most four requests, one per second) with a
plain client User-Agent, timeouts, no automatic retries and a cross-process lock.
Comparisons use local files and saved snapshots without extra live calls.

## Repository

```text
app/
  streamlit_app.py        # Branding, sidebar and source selection
  understat_view.py       # Overview, fixtures, standings and comparisons
  squad_view.py           # Players, charts, filters and profiles
  metric_labels.py        # English field names
  charts.py               # Shared Plotly styling and match charts
src/football_intelligence/
  understat_data.py       # CSV validation, attribution, caching and season adapter
  xgtables_data.py        # xGTables live season and Understat match-xG history
  espn_data.py            # ESPN current-season fixtures and match pages, tables for crests
  web_api.py              # FastAPI routes
  dashboard_client.py     # Optional HTTP client for Streamlit
  analytics.py            # Pure match calculations
scripts/
  check_live.py           # Live coverage check (xGTables)
  fetch_matches.py        # ESPN: current-season matches, past tables for crests
  fetch_history.py        # Past Understat seasons and match pages (xGTables archive)
  extract_brighton.py     # Local CSV extraction
tests/                   # Offline data, cache, API and Streamlit tests
docs/                    # Architecture and data semantics
```

PostgreSQL, dbt, scheduled ingestion, predictive models and Monte Carlo simulations
remain future milestones. Season-end aggregates must not be used as features for
earlier matches without point-in-time evidence.

See [data details](docs/player-data.md), [dashboard behaviour](docs/dashboard.md),
[architecture](docs/architecture.md), and the
[xGTables sources page](https://www.xgtables.io/sources/). Current-season data is
provided by Sportmonks via xGTables; historical xG comes from Understat.
