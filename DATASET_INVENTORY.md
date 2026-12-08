# PitchIQ dataset inventory

These counts describe the local DuckDB registry after the acquisition run. Sizes are DuckDB file bytes. The open event imports are samples, so none of their player totals should be presented as season totals.

| Dataset | Scope | Matches | Player IDs | Events | Shots | Tracking frames | Database bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Football-Data.co.uk Premier League | 2023/24 | 380 | — | — | — | — | 1,060,864 |
| Uploaded D1.csv | 2024/25 | 306 | — | — | — | — | 1,060,864 |
| Uploaded E0 (1).csv | 2024/25 | 380 | — | — | — | — | 1,060,864 |
| Uploaded I1.csv | 2024/25 | 380 | — | — | — | — | 1,060,864 |
| Uploaded SP1.csv | 2024/25 | 380 | — | — | — | — | 1,060,864 |
| StatsBomb World Cup | 2022 legacy final import | 1 | — | 4,407 | 38 | — | 1,585,152 |
| StatsBomb World Cup | 2022 expanded sample | 5 | 256 | 19,123 | 115 | — | 14,168,064 |
| StatsBomb World Cup | 2018 sample | 1 | 44 | 3,589 | 33 | — | 4,730,880 |
| StatsBomb UEFA Euro | 2024 sample | 1 | 52 | 3,610 | 24 | — | 6,041,600 |
| StatsBomb La Liga | 2020/2021 sample | 1 | 44 | 3,891 | 29 | — | 6,303,744 |
| StatsBomb Champions League | 2018/2019 sample | 1 | 46 | 3,165 | 30 | — | 4,468,736 |
| Metrica Sample Game 1 | Anonymized | 1 | 28 | — | — | 100 | 798,720 |
| SkillCorner 2017461 | Australian A-League 2024/25 | 1 | 22 | — | — | 100 | 798,720 |

The 2022 expanded sample includes the previously imported final. Its existing raw files were reused. Three expanded StatsBomb datasets contained 360 freeze-frame points: World Cup 2022 (244,357), UEFA Euro 2024 (52,558), and La Liga (59,720). These are event-linked observations.

## Sources and import commands

Run from the repository root with the same Python environment used for the backend. On Windows substitute `.\.venv\Scripts\python.exe` for `python` if the virtual environment is inactive.

```sh
python scripts/download_statsbomb.py --list
python scripts/download_statsbomb.py --competition 43 --season 106 --limit 5 --match 3857271 --match 3857274 --match 3857276 --match 3857296 --match 3869685
python scripts/download_history.py E0 2023
python scripts/download_history.py F1 2024
python scripts/download_metrica.py --frames 100
python scripts/download_skillcorner.py --match 2017461 --frames 100
python scripts/import_wyscout.py path/to/events.json --competition "League" --season "2017/18"
```

- [StatsBomb Open Data](https://github.com/statsbomb/open-data) supplies competition, match, lineup, event and optional 360 records. Observe its attribution and logo requirements when publishing derived results.
- [Football-Data.co.uk](https://www.football-data.co.uk/data.php) supplies the historical adapter. League codes are E0, SP1, D1, I1 and F1. The Premier League import reused the original E0.csv. Direct F1 download returned a connection reset from this environment. A manual original CSV can be cached at `data/raw/football-data/2425/F1.csv` before running the importer again.
- [Wyscout via Figshare](https://figshare.com/collections/Soccer_match_event_dataset/4415000) supplies the optional local JSON adapter. Retain its attribution and requested research citations. The adapter was tested on a fixture. A real Wyscout file was not imported.
- [Metrica Sports](https://github.com/metrica-sports/sample-data) supplies anonymized tracking samples. Credit Metrica when using its sample publicly.
- [SkillCorner](https://github.com/SkillCorner/opendata) supplies broadcast tracking. The sample contains detected and extrapolated observations. Preserve that flag in analyses and credit SkillCorner.
- Player and dated valuation CSV uploads continue through Data Hub with mapped headers and stable IDs. Provide legally accessible files and their source information. No third-party player-season or valuation file was acquired during this run.

## Schemas and visualizations

| Data required | Normalized tables | Operational visualizations |
| --- | --- | --- |
| Fixture scores and dates | `matches`, `team_matches`, `team_season_stats` | Team radar, standings and trends |
| Provider shots with valid coordinates | `shots` | Shot and goal maps. xG is displayed only when supplied by the source. |
| Positioned events with match, team and optionally player ID | `event_matches`, `events`, `lineups`, `players`, `teams`, `competitions`, `seasons` | Event heatmap for a selected match and team; optionally filter to a player. |
| Completed passes with named recipients and coordinates | `passes` | Passing links at mean origins and destinations for a selected match and team. |
| Recorded player-season inputs and reliable minutes | `player_season_stats` | Player radar, shortlist, similarity and lineup workflows. |
| Positional tracking frames | `tracking_frames` | Frame replay with observed positions, provider clock and ball. |
| Dated and currency-denominated values | `player_market_values` | Inspect and query. Budget filters use valuations recorded in the scoped player-season input. |

Both tracking adapters keep source and display coordinate conventions explicit. Metrica stores the original 0–1 coordinates. SkillCorner stores native centered metres and a normalized display transform. Pitch overlays omit positions outside the playing surface while retaining source observations. The StatsBomb `event_freeze_frames` table is separate from continuous tracking. `carries`, `defensive_actions` and `player_match_stats` support read-only analysis. Derived match statistics include recorded passes, completed passes, assists, goals, shots and source xG. Minutes stay null until validated, so these samples do not produce per-90 values.

AI Analyst also renders bounded carry and defensive maps, source-coded starting formations, and cumulative source xG timelines. Passing sonars, pizza charts, player DNA, and tracking-derived movement metrics remain deferred. No player-name joins or cross-provider metric equivalence are inferred.

## Reliability and deployment

Download scripts bound requests and cache provider bytes. SHA-256 sidecars detect cache corruption. Scoped imports check identity, coordinate ranges and duplicates, and publish databases atomically through the existing registry. Repeated identical scopes reuse cached source files and skip already imported versions. The five-match pipeline accumulates a bounded sample in memory. Storage uses DuckDB; standalone Parquet export and large-scale incremental event partitions remain deferred.

The Render image restores the curated demonstration scopes on startup through these same importers. A verified database already present is reused. The hosted Premier League download is opt-in with provider permission. Manual local imports remain available. Render Free resets instance files on restart, so uploaded CSV data is temporary. See [DEPLOY_RENDER.md](DEPLOY_RENDER.md).

## Verification

The deterministic backend run passed 85 tests, including the five acquisition tests. The Vite production build passed. Chromium verified the five-match shot map, event heatmap, completed pass links and both tracking replays. Live Gemini checks were outside this data regression run.
