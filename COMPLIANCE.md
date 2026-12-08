# Theme 9 acceptance audit

## Agent behavior

| Requirement | Implementation and evidence |
| --- | --- |
| Goal-driven execution | Gemini returns a typed plan. The dispatcher bounds a compound plan to four steps and one SQL tool call. A verified complex goal completed team comparison, points trend and match prediction before interpretation. |
| Real tools and datasets | Specialist tools query the selected read-only DuckDB database or run deterministic calculations over its rows. The Premier League reference season remains 380 matches, 20 teams and 760 team-match rows. The local StatsBomb sample contains 38 shot records from one World Cup match. Uploaded datasets retain their own scope. |
| Observable execution | Agent Activity lists the user goal, proposed steps, status, sanitized arguments, observations, query text, timing and recorded recovery. The trace is returned with the completed response. |
| Uncertainty and partial results | Ambiguous questions can return clarification, unsupported metrics are surfaced, and completed results survive a later failed step or unavailable Gemini interpretation. One schema/syntax repair is permitted on the simple SQL path. |
| Human approval | User-initiated permanent snapshot deletion requires a short-lived backend approval bound to the exact action, session, snapshot ID and revision. Rejection consumes the request. Prohibited actions stay prohibited. No destructive dataset functions are registered. |
| Transparency and evidence | Actual SQL and bound parameters are shown in the Analyst. Results use recorded tables and charts. Sources, sample sizes where supported, and limitations appear with calculations. |

## Feature coverage and data dependencies

See [FEATURE_STATUS.md](FEATURE_STATUS.md) for the individual UI and API scope. Regression coverage includes read-only enforcement, dataset isolation, uploads, reference standings, null/weighted metrics, per-90 statistics, shot and xG aggregation, prediction normalization and chronology, simulation, and unique constrained lineups. Scouting was exercised using deterministic test fixtures. A real player-season file is still required for a live scouting demo. Separate market-valuation files are inspectable but are not implicitly joined to player stats. These capability boundaries remain in the product.

## Verification results

- Full backend run: 86 passed, including live Gemini checks. Pytest reported one Starlette deprecation warning.
- Final focused compliance and SQL run: 41 passed.
- Vite production build succeeded. Browser checks rendered all 16 routes at mobile width and exercised the live compound workflow, snapshot approval and rejection, CSV download, PDF output, dashboard refresh, and the real shot map.
- The 83-file source bundle and seven frontend build artifacts were scanned for the configured key and Google API key patterns. No matches were found.

## Submission and operation

- [README.md](README.md) contains the problem statement, setup, deployment configuration, credentials handling and demonstration sequence.
- The source bundle excludes backend environment values, locally uploaded data, generated DuckDB files, installed dependencies and generated bundles. Supply the source data locally using the included scripts.
- Live Gemini requests require a valid key and provider availability. The local application runs as a single user. Process-local throttling, approvals and PDF bytes are intentionally bounded.
- The checkout has no Git metadata. A remote GitHub repository or Git history could not be audited here. The deployment configuration is supplied; Docker runtime verification requires a Docker installation.

