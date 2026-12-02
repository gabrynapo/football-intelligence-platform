# Brighton player data

The dashboard takes historical player data from the Understat archive that xGTables
publishes, saved by `scripts/fetch_history.py`, or from local files named
`data/pl-players_YYYY-YYYY.csv`, which take precedence when present. The archive's
`club` field and the exports' `team` field are both parsed as a comma-separated club
list and only rows containing Brighton are shown. Both supply the same fields; the
archive has no per-90 columns, so they are derived from minutes (empty for a player
with no minutes), and it adds position, shots, key passes and cards:

| Group | Fields |
| --- | --- |
| Usage | `apps`, `min` |
| Output | `goals`, `NPG`, `a` |
| Expected output | `xG`, `NPxG`, `xA` |
| Possession contribution | `xGChain`, `xGBuildup` |
| Rates | `xG90`, `NPxG90`, `xA90`, `xG90xA90`, `NPxG90xA90`, `xGChain90`, `xGBuildup90` |

The live current season comes from xGTables' `players.csv` (Sportmonks data). It
supplies `apps`, `min`, `goals`, `a`, `xG`, shots and a provider player ID; `xG90` is
derived from xG and minutes. It does not supply `NPG`, `NPxG`, `xA`, `xGChain`,
`xGBuildup`, positions, key passes or cards, and the per-90 rates built on them, so
those fields stay empty (never zero) and the interface lists them as not available.
The adapter validates season, exact Brighton club membership, required columns,
numeric values, duplicate records and fixture boundaries before data reaches the
interface.

## Attribution rule

Rows covering more than one club are retained for transparency but cannot be split
reliably from a season aggregate. They receive `multi_club=true`; player charts and
Brighton-only totals exclude them. Therefore a season with combined rows reports
partial xA and player xG. This protects club totals from being overstated.
xGTables splits a transferred player into one row per club, so live rows never
combine clubs and are always Brighton-only.

The helper below materializes the Brighton tuples for all local seasons without
changing the source files:

```powershell
.venv\Scripts\python.exe scripts\extract_brighton.py
```

It writes `data/processed/brighton-players_YYYY-YYYY.csv`, preserving source fields
and adding the attribution flag. The directory is ignored by Git.

## Interpretation

`xG` and `xA` are expected-goal and expected-assist values supplied by Understat for
seasons up to 2025/26; from 2026/27 `xG` is Sportmonks' model, which is not directly
comparable with Understat's.
`NPxG` and `NPG` exclude penalties. `xGChain` measures expected goals in possessions
where the player participated; `xGBuildup` measures earlier contribution and excludes
the final shot and key pass. These possession metrics overlap between players and
must never be summed as a team total. Per-90 fields are rates and are not season totals.

This is descriptive analysis. Historic season aggregates are not point-in-time
features and must not be used for predictive training before a justified cutoff.
