# PitchIQ

**Ask football. Get evidence.**

PitchIQ is a local football intelligence app for Theme 9, Data & Analytics Agents. It converts natural-language questions into validated read-only SQL, runs them against a selected dataset and shows the actual query alongside charts, data coverage and a grounded explanation. It asks for clarification when the answer depends on an unresolved choice.

## Problem and solution

Football datasets are difficult to explore without knowing database schemas, SQL, or how to interpret statistical measures. PitchIQ turns plain-language goals into bounded, observable SQL and football calculations. It shows the source data, recorded tool results, charts and limitations so users can check the answer.

## Run locally

Requires Python 3.11+ and Node.js 22.12+ or 24+. The commands below assume the repository root.

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
.\.venv\Scripts\python.exe scripts/download_data.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

If the Windows launcher is unavailable, use the full path to the installed Python executable for the first command.

### macOS and Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
.venv/bin/python scripts/download_data.py
.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In the copied `backend/.env`, set `GEMINI_API_KEY` using an API key for your Google AI account. Optionally set `GEMINI_MODEL` to an available Gemini Flash model supporting structured output. A blank model setting discovers a stable Flash model exposed to the account. Restart the backend after editing the environment. Dashboards, dataset import and schema tools work without Gemini credentials.

In a second terminal, start the frontend.

```bash
cd frontend
npm ci
npm run dev
```

On Windows PowerShell, use `npm.cmd` if script execution policy blocks `npm`. Open [http://localhost:5173](http://localhost:5173). If changing the frontend origin or backend URL, update `FRONTEND_ORIGIN` in `backend/.env` and copy `frontend/.env.example` to `frontend/.env` to set `VITE_API_BASE_URL`.

## Data and features

- **AI Analyst** handles scoped questions and follow-ups, shows observable workflow steps, and exposes charts, tables and the executed SQL.
- **Team Analytics** calculates standings, venue splits, last-five form and cumulative season trends from completed matches.
- **Comparison Lab** shows side-by-side results and league-relative percentile scores. Radar values use midranks for ties, use per-match scoring and conceding rates, and invert conceding so a higher score means fewer goals conceded.
- **Data Hub** imports UTF-8 CSVs up to 10 MB, previews 15 rows, and reports schema and missingness. Football CSVs with Date, HomeTeam, AwayTeam, FTHG and FTAG become normalized match and team-match tables. Generic CSVs retain their columns and can be queried in the Analyst.

The default is [Football-Data.co.uk English Premier League 2023/24 CSV](https://www.football-data.co.uk/mmz4281/2324/E0.csv). See the [column documentation](https://www.football-data.co.uk/notes.txt). If the downloader cannot connect, download the CSV manually, place it at `data/raw/E0.csv` and rerun the script. The import ignores betting columns. Raw files and generated databases are Git-ignored because redistribution rights for the source dataset were not established. Keep local copies for development and the demo.

Football uploads use day-first dates and a July-to-June season convention. Missing match statistics stay null, and incomplete fixtures do not enter calculations. Shot accuracy and goal conversion use paired totals. The default import checks season completeness. The test suite checks 380 matches, 20 teams, 760 team-match records, Manchester City's 91 points and 96 goals, Arsenal's 89 points and 29 goals conceded, and Liverpool's 82 points.

## PitchIQ 2.0

The sidebar now includes Discover, Opposition Scout, Performance Trends, What-If Lab, Match Centre, Reports, My Dashboard, Saved Analyses, AI Player Scout, Hidden Gems, Starting XI and Tactical Analysis. See [FEATURE_STATUS.md](FEATURE_STATUS.md) for module scope and [COMPLIANCE.md](COMPLIANCE.md) for the Theme 9 audit.

### New datasets

See [DATASET_INVENTORY.md](DATASET_INVENTORY.md) for the verified provider samples, schema coverage, import commands and deployment limits.

Use the upload type in Data Hub to choose player stats, profiles, market valuations or compatible shot events. Use canonical headers or enter a mapping object from canonical names to source names, for example `{"player_id":"Registration Number"}`. Player season statistics require `player_id`, `player_name`, `team`, `competition`, `season`, `minutes` and position or primary position. Keep one row per player ID, competition, season and club stint. Uploads preserve original bytes in a private local archive. Separate profiles or valuations are inspectable through the Analyst. The scouting tools use valuations included with the player statistics and require one currency and valuation date for budgeted filters. They do not merge separate datasets or infer identity from names.

To import the local tactical demonstration from [StatsBomb Open Data](https://github.com/statsbomb/open-data), run from the repository root using the same startup Python interpreter.

```powershell
.\.venv\Scripts\python.exe scripts/download_statsbomb.py --list
.\.venv\Scripts\python.exe scripts/download_statsbomb.py --competition 43 --season 106 --match 3869685 --limit 1
```

This selects one 2022 World Cup match, not the Premier League season. The importer caches source JSON in the ignored `data/raw/statsbomb/` directory and normalizes matches, events, lineups and shots. StatsBomb asks publishers of derived research or analysis to attribute StatsBomb and use its logo from the media pack. See its [Open Data terms](https://github.com/statsbomb/open-data#terms--conditions). To upload comparable shot CSVs, use `shot_id`, `match_id`, `team`, `competition`, `season`, `x`, `y`, `minute` and `outcome`. Coordinates must already use the 120 × 80 attacking frame. Optional xG remains null if missing.

### Advanced analysis methods

- The planner can select one registered tool for a straightforward task or plan up to four tool steps for a compound goal. Agent Activity shows completed and failed steps, timings, sanitized parameter summaries and SQL evidence. A failed step leaves the other results available. The registry includes discovery, opposition, performance trends, prediction, simulation, player similarity, hidden gems, lineup optimization and shot analysis. Typed arguments and the selected dataset are checked before dispatch. Gemini interprets calculated results. The existing raw SQL workflow continues to use its parser, validator and isolated read-only worker.
- The independent Poisson predictor estimates venue-specific attack and defensive factors against league scoring averages, shrinks each estimate by five league-average matches and reports normalized probabilities. Backtesting trains strictly before each match date and reports Brier score, log loss and accuracy against an earlier-fixture frequency baseline.
- Player similarity compares shared position metrics using weighted standardized distance and observed statistics per 90 minutes. Starting XI maximizes the sum of positional percentiles without repeating player IDs. For a budget constraint, the solver keeps cost/score alternatives that are not dominated and rejects oversized pools or infeasible constraints.
- Saved snapshots and dashboard layouts stay in localStorage. Refresh uses approved analytical requests with validated inputs. PDF reports are generated from fresh evidence through allowlisted report builders. Downloads use UUIDs and a short local process cache.

### Expanded demo

After the original demo, run Discover and open the evidence query. Generate an Arsenal opposition report, edit one fixture in What-If Lab, then switch to Match Centre to show predicted probabilities and the dated backtest. Save an analysis, add it to My Dashboard, and use its report action to preview the PDF where available. In Tactical Analysis, switch to the imported World Cup subset, plot shots and toggle Goals only. Present the player pages only after loading a suitable real player-season file.

## Architecture and security

```mermaid
flowchart LR
    UI[React interface] --> API[FastAPI]
    API --> Import[Trusted CSV importer]
    Import --> DB[(One DuckDB file per dataset)]
    API --> Planner[Gemini structured planner]
    Planner --> Validator[SQLGlot allowlist and scope validation]
    Validator --> Worker[Time-limited read-only subprocess]
    Worker --> DB
    Worker --> Evidence[Rows and coverage]
    Evidence --> Interpreter[Gemini structured interpretation]
    Evidence --> UI
    Interpreter --> UI
```

React, Vite, Tailwind CSS, React Router, Recharts and Lucide power the interface. The backend uses Python, FastAPI, Uvicorn, the official Google Gen AI SDK, DuckDB, pandas, SQLGlot and Pydantic.

Upload ingestion uses a generated ID, isolated database and atomic file replacement. The planner is offered schema and metrics with no database connection or tools. SQLGlot permits a single SELECT, validates allowed constructs and functions, and resolves scopes and columns. Execution occurs in a killable local subprocess with an eight-second deadline, two DuckDB threads, a memory limit, external access and extension auto-loading disabled, and a cap on returned rows and bytes. Trusted analytics bind team and season values as SQL parameters. Rejected SQL is never retried. One repair is allowed for a recoverable syntax or binding error.

## Verification and demo

From `backend/`, run `../.venv/bin/python -m pytest -q` on macOS/Linux or `..\.venv\Scripts\python.exe -m pytest -q` on Windows. The optional live Gemini test runs when a key is configured. Use `-k real_gemini_smoke` to run it separately. With the complete season imported and a key configured, run the same pytest command with `tests/test_live_workflow.py` to verify the full live workflow. From `frontend/`, run `npm run build` or `npm.cmd run build`.

1. Open Data Hub and inspect `team_matches`. Upload a CSV and open its schema and preview.
2. On the default dataset, ask “Which five teams scored the most goals?” Expand the result table, SQL and workflow.
3. Ask “Which team is the best?” Choose a clarification such as league points.
4. Ask “Compare Arsenal and Liverpool by goals scored,” followed by “Now compare their defensive performance.”
5. Open Comparison Lab, select two clubs, and continue the comparison in AI Analyst.
6. Ask “Which striker has the highest xG?” The selected season lacks player-level xG.

## Container deployment

Docker Compose configuration is included for local staging. Start from the repository root after copying `backend/.env.example` to `backend/.env` and setting the backend key.

```bash
docker compose build
docker compose run --rm api python scripts/download_data.py
docker compose up
```

Open [http://localhost:8080](http://localhost:8080). The browser reaches the API through the same-origin web proxy. The key is passed only to the API container. Only the web proxy binds a host port and it binds loopback by default. The data volume is populated through trusted ingestion. For remote public hosting add HTTPS, authenticated access where appropriate, shared rate limits and persistent metadata as needed. The included local approval store, report cache and rate limits are process-local.

## Approval and rate limiting

The agent tool policy permits read-only analytics and prohibits modification of source data, external imports initiated by the agent, and arbitrary execution. Reversible application metadata edits are user-driven. To permanently delete a saved snapshot, Saved Analyses requests a backend approval that expires after three minutes and binds the browser session, exact snapshot ID and revision. Approval or rejection consumes it once. Only the browser can apply an approved deletion to the matching local snapshot. It cannot authorize database writes.

Analyst requests, Gemini-enabled opposition reports and report generation share an in-process limiter with 16 requests per client per minute and four concurrent requests. The service sends HTTP 429 and Retry-After when throttled. The multi-tool agent limits each plan to four operations and one SQL tool call, runs independent steps in plan order, and retains completed evidence when a step or Gemini interpretation fails. Simple SQL keeps one bounded syntax repair and never retries prohibited statements.

## Live demo runbook

### Start the existing Windows checkout

Use two PowerShell terminals. The local checkout already has its dependencies, imported season, and backend configuration. If setting up a fresh checkout, complete the installation and credential steps above first.

Terminal 1 runs the API.

```powershell
# Run from the PitchIQ checkout root.
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Terminal 2 runs the web app.

```powershell
# Run from the PitchIQ checkout root in Terminal 2.
Set-Location frontend
npm.cmd run dev -- --host localhost --port 5173 --strictPort
```

Open [PitchIQ](http://localhost:5173/). If those URLs already respond, use the running servers. Start only one backend and one frontend. Restart the backend after changing `backend/.env`.

### Check the demo before presenting

Run the preflight ahead of the live presentation so it does not compete with the demo for Gemini quota.

```powershell
Invoke-RestMethod 'http://localhost:8000/api/health'
Invoke-RestMethod 'http://localhost:8000/api/analytics/overview?dataset_id=epl-2324'

$body = @{
  dataset_id = 'epl-2324'
  question = 'Which five Premier League teams scored the most goals in 2023/24? Show a bar chart.'
} | ConvertTo-Json -Compress
$result = Invoke-RestMethod 'http://localhost:8000/api/agent/ask' -Method Post -ContentType 'application/json' -Body $body -TimeoutSec 120
$result | Select-Object status, row_count, answer, workflow_steps
```

Expected results are `gemini_configured=True`, `read_only=True`, 380 matches, 20 teams, 760 team-match rows and a live query with five rows. Man City leads on 96 goals. The workflow should include successful SQL execution and Gemini interpretation.

### Present in this order

1. Open **Data Hub** on Premier League 2023/24. Show the source, switch the schema table to `team_matches`, and point to the preview. If the judges ask about uploads, import `data/raw/E0.csv` through the file picker, show its schema, then switch back to the default dataset before asking questions.
2. Open **AI Analyst** and submit the preflight question. Hover over a bar, show the result table, then expand **Executed SQL** and **Workflow**. Confirm the chart and explanation agree with the table.
3. Ask “Which team is the best?” and choose the league-points option. Confirm that clarification runs without SQL and the subsequent query returns Man City with 91 points.
4. Open **Comparison Lab**, select Arsenal and Liverpool, and show how the radar scores and raw metric table differ. Switch to **Team Analytics** and show Arsenal’s cumulative points ending at 89.
5. If time allows, ask “Which striker has the highest xG?” The Analyst should explain that this CSV lacks player-level expected goals without executing SQL.

For the compound workflow, ask: “Compare Arsenal and Liverpool in 2023/24, analyze Arsenal’s recent points trend, and predict a hypothetical match with Arsenal at home and Liverpool away.” Open **Agent Activity** and inspect the comparison, trend and prediction observations. To demonstrate approval, save a snapshot, request deletion in Saved Analyses, and select Reject. The snapshot should remain saved.

Run each Analyst request after the previous one finishes. If Gemini returns a rate limit or temporary outage, use Data Hub, Team Analytics and Comparison Lab while waiting. Those screens continue to calculate from DuckDB. Retry the live Analyst when Gemini is available. A Gemini outage blocks the natural-language steps of the demo.

### Theme 9 acceptance checks

| Requirement | Demonstration |
| --- | --- |
| Analyze a real dataset | Import the attributed CSV and inspect schema and rows in Data Hub. |
| Accept natural-language questions and clarify ambiguity | Submit the goals question, then ask “Which team is the best?” and select a criterion. |
| Show the executed query | Open the SQL panel and copy the statement that DuckDB ran. |
| Enforce read-only execution | The backend validates before execution and opens the selected database read-only. The SQL suite exercises destructive commands, external reads, nested queries and extension controls. |
| Explain results with evidence | Match the chart and explanation to the result table and coverage. |

## Limitations

This is a single-user local MVP. The default source contains team-level historical match statistics, with no player or event records. Coverage summaries in the Analyst describe the dataset, while the SQL and output describe the selected query scope. Gemini receives the question, schema, bounded context and a bounded sample of result rows when invoked. Use generic CSVs you are authorized to send to your model provider. Standings use points, goal difference and goals scored before alphabetical ordering for exact ties. Future work could add per-query coverage, evidence citations for individual claims, and additional league calendars.

