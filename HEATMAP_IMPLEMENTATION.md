# PitchIQ heatmaps

The **Heatmaps** page is under **Players & Tactics**. Select a spatial event dataset, competition, season and match. Choose a team or player when needed. The engine uses the registered DuckDB dataset and provider pitch coordinates without fetching data during analysis.

## Source and controls

The reference dataset is StatsBomb FIFA World Cup 2022, including Argentina vs France (3869685). Match imports use the existing bounded StatsBomb adapter. The optional `python scripts/download_statsbomb.py --provider-catalog` command inspects the upstream public catalog via statsbombpy. For published outputs, credit StatsBomb and use its official logo as described in the source terms. [StatsBomb Open Data and publication terms](https://github.com/hudl/open-data#terms--conditions)

Use **Data Hub → Import a CSV → Heatmap events (120 x 80)** for mixed action CSVs. This importer validates StatsBomb-oriented positions and retains recorded identities and optional fields. **Shot events (120 × 80)** is for shot-only files. Match IDs stay available to filters and exports while visible table columns omit them.

Activity, attacking-third actions, defensive actions, pass starts and ends, carries, shot density, recorded xG, and average action positions are available where supported by the source. Touches require explicit Touch records. Per-90 rates require verified full-match playing minutes for one player. The reference import has neither verified minutes nor explicit touches. Understat season aggregates lack event coordinates.

A/B comparisons share pitch orientation, scale and normalization. Difference maps are A minus B. The Heatmaps page supports comparing subjects in one match or comparing halves. The API also accepts two recorded matches. Zones summarize unsmoothed observations by thirds, channels, their intersections, and penalty areas. These positions describe observed actions and cannot establish continuous movement or pitch control.

The interactive gallery provides cell and zone details, fullscreen, PNG, saved analysis, and an Analyst follow-up. Heatmap results can be added directly to the dashboard and refreshed from their saved filters. Use **Create heatmap PDF** to open an attributed report.

## API and agent

- `GET /api/tactics/heatmaps/options` returns match scope, available filters and layer coverage.
- `POST /api/tactics/heatmaps/generate` returns a density grid or mean action positions, PNG, zone statistics and executed SQL.
- `POST /api/tactics/heatmaps/compare` returns two consistently scaled maps and, when both contain events, their difference.
- `POST /api/tactics/heatmaps/zones` returns zone statistics without rendering.

Analyst dispatches typed read-only tools for match listing, event coverage, player/team/defensive/passing/xG heatmaps, comparison, zones, and tactical reports. Traces include bound SQL, source counts and generated artifacts. An example prompt is “Show the xG heatmap for Argentina in the World Cup final, match 3869685.”

Requests accept one match per side, up to 25,000 validated events per side, and bins of 5, 10 or 20 source units. The renderer uses mplsoccer with Matplotlib Agg and closes each figure. One render runs at a time, and a ten-entry in-process cache is keyed on dataset file version and validated parameters.

## Verification and deployment

The complete backend run passed 132 tests. A fresh local registry restored the five-match default and rendered its 20-shot Argentina xG map. A live compound Analyst request completed the defensive and xG heatmap tools. Chromium rendered Argentina's 20-shot xG map and the same artifact inline in AI Analyst with three recorded steps. The production frontend build passed. PNG bytes were verified, including the PNG signature in the browser download link. Chromium verified the CSV preview without Match ID and the uploaded heatmap at a 390-pixel viewport. See the project deployment guide for existing authentication and dataset initialization.

Merge `codex/advanced-heatmaps` into your Render service's deployment branch. Keep Docker and `./Dockerfile.render`, then use **Manual Deploy → Deploy latest commit** if auto-deploy is off. Existing default datasets restore through the startup worker. On Render, select the restored StatsBomb sample under **Heatmaps**. [Render deployment guide](DEPLOY_RENDER.md)
