import csv
import io
import re
from contextlib import contextmanager
from statistics import mean, pstdev
from time import perf_counter
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.agent import gemini_client, prompts
from app.agent.schemas import Interpretation
from app.database.connection import dataset_path, open_readonly
from app.database.queries import metadata, records
from app.routes.analytics import football_connection, resolve_team, select_season

router = APIRouter(prefix="/api")

class Scope(BaseModel):
    dataset_id: str = Field(default="epl-2324", max_length=40)
    season: str | None = Field(default=None, max_length=24)
    competition: str | None = Field(default=None, max_length=160)

class Discovery(Scope):
    team: str | None = Field(default=None, max_length=150)
    category: Literal["all", "attack", "defence", "efficiency", "form", "discipline"] = "all"

class Opposition(Scope):
    team: str = Field(min_length=1, max_length=150)
    own_team: str | None = Field(default=None, max_length=150)
    interpret: bool = True

@contextmanager
def football_scope(scope):
    with football_connection(scope.dataset_id, scope.competition) as con:
        yield con, select_season(con, scope.season), metadata(con)

def envelope(start, kind, title, info, season, rows, evidence, methodology, **fields):
    return {"status": "query", "analysis_id": uuid4().hex, "analysis_type": kind,
            "title": title, "dataset_id": info["id"], "data_source": info,
            "season": season, "columns": list(rows[0]) if rows else [], "rows": rows,
            "sql_queries": evidence, "calculation_method": methodology,
            "execution_time_ms": round((perf_counter() - start) * 1000),
            "workflow_steps": ["Opened selected dataset read-only", "Executed parameterized analysis"],
            **fields}

DISCOVERY_SQL = """SELECT team, played AS matches, home_advantage,
    goals_per_match, 1.0 * goals_conceded / NULLIF(played,0) AS conceded_per_match,
    conversion_rate, conversion_rate_coverage, yellow_cards,
    yellow_cards_coverage, points_per_match
FROM team_season_stats WHERE season = ? AND played >= 8 ORDER BY team"""

HYPOTHESES = {
    "home_advantage": ("Home performance gap", "form", True, 0.5, None),
    "points_per_match": ("Points pace", "form", True, 0.4, None),
    "goals_per_match": ("Scoring output", "attack", True, 0.35, None),
    "conceded_per_match": ("Goals conceded per match", "defence", False, 0.3, None),
    "conversion_rate": ("Shot conversion (%)", "efficiency", True, 3, "conversion_rate_coverage"),
    "yellow_cards": ("Yellow cards", "discipline", False, 6, "yellow_cards_coverage"),
}

@router.post("/discover")
def discover(request: Discovery):
    start = perf_counter()
    with football_scope(request) as (con, season, info):
        team = resolve_team(con, request.team, season) if request.team else None
        peers = records(con, DISCOVERY_SQL, [season])
    findings = []
    for key, (title, category, higher, threshold, coverage_field) in HYPOTHESES.items():
        if request.category not in {"all", category}:
            continue
        values = [row for row in peers if row[key] is not None and
                  (not coverage_field or row[coverage_field] >= max(8, row["matches"] * .7))]
        if len(values) < 3:
            continue
        benchmark = sum(row[key] for row in values) / len(values)
        selection = [row for row in values if not team or row["team"] == team]
        if not selection:
            continue
        direction = 1 if higher else -1
        best = max(selection, key=lambda row: direction * (row[key] - benchmark))
        gap = best[key] - benchmark
        if abs(gap) < threshold:
            continue
        finding = {"team": best["team"], "finding": title, "metric": key, "value": round(best[key], 3),
                   "league_mean": round(benchmark, 3), "difference": round(gap, 3),
                   "matches": best["matches"], "recorded": best[coverage_field] if coverage_field else best["matches"],
                   "peer_teams": len(values)}
        findings.append((abs(gap) / threshold, finding))
    rows = [row for _, row in sorted(findings, key=lambda item: -item[0])]
    return envelope(start, "discover", "Discovered insights", info, season, rows,
                    [{"sql": DISCOVERY_SQL, "parameters": [season]}],
                    "Run one bounded query and compare six predefined metrics with the mean of eligible team-season aggregates. Rank descriptive gaps by their size relative to metric-specific thresholds. Require eight matches and at least three peers.",
                    summary=f"{len(rows)} findings met the coverage and gap thresholds.",
                    limitations=["Descriptive comparisons. Statistical significance was not tested."],
                    filters=request.model_dump(), sample_size=len(peers))

OPPONENT_SQL = """SELECT match_date, opponent, venue, result, points, goals_for, goals_against,
    shots, shots_on_target, clean_sheet, yellow_cards, red_cards
FROM team_matches WHERE season = ? AND team = ? ORDER BY match_date DESC, match_id DESC"""
SPLITS_SQL = """SELECT venue, COUNT(*) AS matches, AVG(points) AS points_per_match,
    SUM(goals_for) AS goals_scored, SUM(goals_against) AS goals_conceded
FROM team_matches WHERE season = ? AND team = ? GROUP BY venue ORDER BY venue"""
RANK_SQL = """WITH ranked AS (
  SELECT *, RANK() OVER (ORDER BY points DESC, goal_difference DESC, goals_scored DESC) AS league_rank
  FROM team_season_stats WHERE season = ?
) SELECT team, league_rank, played, points, goals_scored, goals_conceded, win_pct, shots_per_match,
shots_on_target_per_match, conversion_rate, shot_accuracy, clean_sheets, yellow_cards, red_cards,
home_performance, away_performance FROM ranked WHERE team = ?"""
HALVES_SQL = """WITH perspective AS (
  SELECT home_goals AS goals, home_halftime_goals AS halftime
    FROM matches WHERE season = ? AND home_team = ?
  UNION ALL
  SELECT away_goals, away_halftime_goals FROM matches WHERE season = ? AND away_team = ?
) SELECT COUNT(halftime) AS recorded, SUM(halftime) AS first_half,
  SUM(goals - halftime) AS second_half FROM perspective WHERE halftime BETWEEN 0 AND goals"""

@router.post("/opposition/report")
def opposition(request: Opposition):
    start = perf_counter()
    with football_scope(request) as (con, season, info):
        team = resolve_team(con, request.team, season)
        own = resolve_team(con, request.own_team, season) if request.own_team else None
        if team == own:
            raise HTTPException(422, "Choose a different reference team.")
        args = [season, team]
        queries = [(RANK_SQL, args), (OPPONENT_SQL, args), (SPLITS_SQL, args), (HALVES_SQL, args * 2)]
        stats, matches, splits, halves = [records(con, sql, params) for sql, params in queries]
    result = envelope(start, "opposition", f"{team} opposition report", info, season, matches[:5],
                      [{"sql": sql, "parameters": params} for sql, params in queries],
                      "Season aggregates and league rank use completed fixtures. Venue splits and scoring halves use each recorded team-perspective match.",
                      summary=f"{team} is ranked {stats[0]['league_rank']} with {stats[0]['points']} points from {stats[0]['played']} matches.",
                      metrics=stats[0], tables={"Venue splits": splits, "Scoring halves": halves,
                        "Points dropped": [row for row in matches if row["points"] < 3],
                        "Against reference team": [row for row in matches if row["opponent"] == own]},
                      filters=request.model_dump(), sample_size=len(matches),
                      limitations=["Match aggregates do not describe formations, pressing or spatial weaknesses."], insights=[])
    if request.interpret:
        try:
            narrative = gemini_client.generate(prompts.EXPLAIN + " For an opposition report, identify supported strengths, weaknesses and a question to investigate.", {
                "purpose": result["title"], "season": season, "metrics": stats[0], "tables": result["tables"], "recent_matches": result["rows"],
            }, Interpretation)
            result["insights"] = [narrative.answer, *narrative.insights]
            result["limitations"].extend(narrative.limitations)
            result["workflow_steps"].append("Gemini interpreted verified statistics")
        except gemini_client.ModelUnavailable as exc:
            result["limitations"].append(str(exc))
    return result

TREND_METRICS = {
    "points": ("points", None), "goals_for": ("goals_for", None),
    "goals_against": ("goals_against", None), "shots": ("shots", None),
    "shots_on_target": ("shots_on_target", None),
    "shot_accuracy": ("shots_on_target", "shots"), "conversion_rate": ("goals_for", "shots"),
    "clean_sheet": ("clean_sheet", None), "yellow_cards": ("yellow_cards", None),
    "red_cards": ("red_cards", None),
}
TREND_SQL = """SELECT match_id, match_date, opponent, venue, points, goals_for, goals_against,
    shots, shots_on_target, clean_sheet, yellow_cards, red_cards
FROM team_matches WHERE season = ? AND team = ? AND (? = 'all' OR venue = ?)
ORDER BY match_date, match_id"""

def statistic(rows, numerator, denominator):
    usable = [row for row in rows if row[numerator] is not None and
              (denominator is None or row[denominator] is not None)]
    if not usable:
        return None, 0
    total = sum(row[numerator] for row in usable)
    if denominator is None:
        return total / len(usable), len(usable)
    exposure = sum(row[denominator] for row in usable)
    return (100 * total / exposure if exposure else None), len(usable)

@router.get("/trends/team")
def trend(team: str, dataset_id: str = "epl-2324", season: str | None = None,
          metric: Literal["points", "goals_for", "goals_against", "shots", "shots_on_target", "shot_accuracy",
                          "conversion_rate", "clean_sheet", "yellow_cards", "red_cards"] = "points",
          window: int = Query(default=5, ge=2, le=15),
          venue: Literal["all", "home", "away"] = "all", competition: str | None = None):
    start = perf_counter()
    scope = Scope(dataset_id=dataset_id, season=season, competition=competition)
    with football_scope(scope) as (con, season, info):
        team = resolve_team(con, team, season)
        args = [season, team, venue, venue]
        matches = records(con, TREND_SQL, args)
    numerator, denominator = TREND_METRICS[metric]
    baseline, recorded = statistic(matches, numerator, denominator)
    rows = []
    running_total = 0
    for i, match in enumerate(matches):
        value, _ = statistic([match], numerator, denominator)
        rolling, count = statistic(matches[max(0, i - window + 1):i + 1], numerator, denominator)
        if denominator is None and value is not None:
            running_total += value
        rows.append({"date": match["match_date"], "opponent": match["opponent"], "venue": match["venue"],
                     "value": value, "rolling": rolling if count >= 2 else None, "baseline": baseline,
                     "cumulative": running_total if denominator is None and value is not None else None})
    observed = [(i, row["value"]) for i, row in enumerate(rows) if row["value"] is not None]
    slope = None
    if len(observed) >= 5:
        x_bar = mean(x for x, _ in observed)
        y_bar = mean(y for _, y in observed)
        slope = sum((x - x_bar) * (y - y_bar) for x, y in observed) / sum(
            (x - x_bar) ** 2 for x, _ in observed
        )
        deviation = pstdev(y for _, y in observed)
        for row in rows:
            value = row["value"]
            row["unusual"] = bool(deviation and value is not None and abs(value - y_bar) >= 2 * deviation)
    middle = len(matches) // 2
    first, first_count = statistic(matches[:middle], numerator, denominator)
    second, second_count = statistic(matches[middle:], numerator, denominator)
    recent = statistic(matches[-window:], numerator, denominator)[0]
    return envelope(start, "trend", f"{team} performance trend", info, season, rows,
                    [{"sql": TREND_SQL, "parameters": args}],
                    "Chronological rolling windows use recorded observations only. Rates use summed paired totals; additive metrics use per-match averages. Cumulative values omit missing observations.",
                    summary=f"{recorded} of {len(matches)} fixtures contain the inputs for {metric.replace('_', ' ')}.",
                    metrics={"season_baseline": baseline, "recent_window": recent,
                             "first_half": first if first_count >= 2 else None,
                             "second_half": second if second_count >= 2 else None, "slope_per_fixture": slope},
                    chart={"type": "line", "title": metric.replace("_", " ").capitalize(),
                           "x_key": "date", "y_keys": ["value", "rolling", "baseline"]} if baseline is not None else None,
                    limits={"rolling_minimum": 2}, filters={"team": team, "metric": metric, "window": window, "venue": venue},
                    sample_size=len(matches), data_coverage={"recorded": recorded, "total": len(matches)},
                    limitations=["Slope and unusual observations require five recorded matches. Unusual values are at least two population standard deviations from the observed mean. No significance test was performed."])

Cell = str | int | float | bool | None

class ExportRequest(BaseModel):
    columns: list[str] = Field(min_length=1, max_length=128)
    rows: list[dict[str, Cell]] = Field(max_length=500)
    title: str = Field(default="pitchiq-results", max_length=120)

def spreadsheet_cell(value):
    if isinstance(value, str) and (value.lstrip().startswith(("=", "+", "-", "@")) or
                                  value.startswith(("\t", "\r", "\n"))):
        return "'" + value
    return value

@router.post("/export/csv")
def export_csv(request: ExportRequest):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(map(spreadsheet_cell, request.columns))
    writer.writerows([spreadsheet_cell(row.get(column)) for column in request.columns] for row in request.rows)
    name = re.sub(r"[^a-zA-Z0-9_-]+", "-", request.title).strip("-")[:80] or "pitchiq-results"
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})

