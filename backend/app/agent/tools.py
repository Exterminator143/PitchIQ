"""Bounded dispatcher for explicitly registered deterministic analyses."""

import json
from time import perf_counter

import duckdb
from fastapi import HTTPException
from pydantic import ValidationError

from app.agent import gemini_client, prompts
from app.agent.schemas import Activity, Interpretation
from app.database.connection import dataset_path, open_readonly
from app.database.queries import QueryFailed, records
from app.database.validator import QuerySyntax, UnknownColumn, UnsafeSQL

DESCRIPTIONS = {
    "team_matches": {
        "compare_teams": "Provide team_a and team_b, and optional season. Include competition for multi-league datasets. Returns verified comparative metrics.",
        "discover": "Optional competition, season, team and category (all/attack/defence/efficiency/form/discipline).",
        "opposition": "Provide team and optional own_team, competition and season.",
        "prediction": "Provide home_team and away_team, with optional competition, season, training_end ISO date and recent_weight [0,1].",
        "simulation": "Provide competition, season and changes [{match_id,home_goals,away_goals}]. If the fixture ID is unknown provide home_team, away_team, home_goals and away_goals, with the club associated with each score. Use the selected ID if supplied in clarification.",
        "trend": "Provide team, optional competition, season, metric (points/goals_for/goals_against/shots/shots_on_target/shot_accuracy/conversion_rate/clean_sheet/yellow_cards/red_cards), window 2-15 and venue.",
    },
    "player_stats": {
        "similar": "Provide competition, season, player_id and reference_team. Optional count, minimum_minutes and maximum_age.",
        "gems": "Provide competition, season, position GK/DEF/MID/FWD. Optional minimum_percentile, metric, maximum_age and minimum_minutes.",
        "lineup": "Provide competition, season and formation. Optional unit (full or attack), minimum_age, maximum_age, minimum_minutes, club, nationality, maximum_value, currency, valuation_date, locks and allow_minutes_fallback. Use attack for an attacking-unit request. When positional performance is unavailable, eligible goalkeeper and defender picks can use recorded minutes and have no performance score. Partial selections expose positional coverage.",
    },
    "events": {
        "shots": "Provide competition and season. Optional team, match_id, player_id, goals_only and min_xg.",
    }
}

class ToolClarification(Exception):
    def __init__(self, question, options):
        super().__init__(question)
        self.options = options

def scenario_arguments(dataset_id, arguments, clarification):
    from app.routes.match_lab import Score, Scenario, fixtures
    if "changes" in arguments:
        return Scenario(dataset_id=dataset_id, **arguments)
    fields = {"home_team", "away_team", "home_goals", "away_goals"}
    if not fields <= arguments.keys():
        raise ToolClarification("Which fixture and hypothetical scores should be simulated?", [])
    season = arguments.get("season")
    competition = arguments.get("competition")
    options = fixtures(dataset_id, season, competition)["fixtures"]
    first, second = arguments["home_team"], arguments["away_team"]
    matches = [row for row in options if {str(first).casefold(), str(second).casefold()} ==
               {row["home_team"].casefold(), row["away_team"].casefold()}]
    if not matches:
        raise HTTPException(422, "These clubs do not share a recorded fixture in the selected season.")
    labels = {f"{row['match_date']} · {row['home_team']} {row['home_goals']}–{row['away_goals']} {row['away_team']} (ID {row['match_id']})": row
              for row in matches[:10]}
    if clarification in labels:
        row = labels[clarification]
    elif len(matches) == 1:
        row = matches[0]
    else:
        raise ToolClarification("Which recorded fixture should change?", list(labels))
    h, a = arguments["home_goals"], arguments["away_goals"]
    if row["home_team"].casefold() != str(first).casefold():
        h, a = a, h
    return Scenario(dataset_id=dataset_id, season=season, competition=competition, changes=[Score(match_id=row["match_id"], home_goals=h, away_goals=a)])

def tool_scope(schema):
    return schema.get("dataset_type", "team_matches" if schema["football"] else "generic")

def player_names(dataset_id, schema, question):
    if tool_scope(schema) != "player_stats":
        return []
    # Match names against actual rows using bound values, capped before sending context to Gemini.
    words = [word for word in question.split()[:32] if len(word.strip(".,?!")) >= 3]
    words = [word.strip(".,?!").lower() for word in words]
    if not words:
        return []
    with open_readonly(dataset_path(dataset_id)) as con:
        return records(con, """SELECT player_id, player_name, team, competition, season, position
            FROM player_season_stats
            WHERE EXISTS (SELECT 1 FROM UNNEST(?::VARCHAR[]) words(term)
                          WHERE CONTAINS(lower(player_name), term))
            ORDER BY minutes DESC NULLS LAST, player_id LIMIT 35""", [words])

def run_tool(dataset_id, schema, name, arguments, clarification):
    from app.routes import analytics, intelligence, match_lab, scouting, tactics
    from app.safety import Safety, classify
    from app.agent.visualizations import KINDS, run_visualization
    from app.agent.heatmap_tools import TOOLS, run as heatmap_tool
    if classify(name) is not Safety.READ_ONLY:
        raise HTTPException(403, "This action is prohibited for the analytics agent.")
    if name != "execute_readonly_query" and name not in KINDS and name not in TOOLS and name not in DESCRIPTIONS.get(tool_scope(schema), {}):
        raise HTTPException(422, "This analysis is unavailable for the selected dataset.")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError as exc:
            raise HTTPException(422, "The planner did not supply valid parameters.") from exc
    if not isinstance(arguments, dict) or len(arguments) > 24 or "dataset_id" in arguments:
        raise HTTPException(422, "The analysis parameters are invalid.")
    if name in TOOLS:
        return heatmap_tool(dataset_id, name, arguments, clarification)
    if name in KINDS:
        return run_visualization(dataset_id, schema, name, arguments)
    if name == "execute_readonly_query":
        from app.agent.multi import sql_tool
        return sql_tool(dataset_id, schema, arguments)
    if name == "compare_teams":
        from time import perf_counter
        start = perf_counter()
        model = analytics.Compare(dataset_id=dataset_id, **arguments)
        if set(arguments) - set(analytics.Compare.model_fields):
            raise HTTPException(422, "Unsupported comparison parameters.")
        values = analytics.compare(model)
        sql = "SELECT *, goals_conceded / NULLIF(played, 0) AS goals_conceded_per_match FROM team_season_stats WHERE season = ? ORDER BY points DESC, goal_difference DESC, goals_scored DESC, team"
        return intelligence.envelope(start, name, "Team comparison", schema, values["season"], values["metrics"],
            [{"sql": sql, "parameters": [values["season"]]}],
            "Compare recorded season aggregates. Each row gives the metric for team A and team B, and the metric-specific advantage.",
            summary=f"{values['team_a']} (A) and {values['team_b']} (B).", limitations=[])
    if name == "simulation":
        return match_lab.simulate(scenario_arguments(dataset_id, arguments, clarification))
    if name == "trend":
        try:
            parsed = tactics_validation_trend(dataset_id, arguments)
        except ValidationError as exc:
            raise HTTPException(422, "The selected trend parameters are invalid.") from exc
        return intelligence.trend(**parsed)
    registry = {
        "discover": (intelligence.Discovery, intelligence.discover),
        "opposition": (intelligence.Opposition, intelligence.opposition),
        "prediction": (match_lab.Prediction, match_lab.match_prediction),
        "similar": (scouting.Similar, scouting.similar),
        "gems": (scouting.Gems, scouting.hidden_gems),
        "lineup": (scouting.Lineup, scouting.lineup),
        "shots": (tactics.ShotFilter, tactics.event_evidence),
    }
    model, execute = registry[name]
    if name == "opposition":
        arguments = {**arguments, "interpret": False}
    validated = model(dataset_id=dataset_id, **arguments)
    supplied = set(arguments)
    if supplied - set(model.model_fields):
        raise HTTPException(422, "The planner supplied unsupported analysis parameters.")
    return execute(validated)

def tactics_validation_trend(dataset_id, arguments):
    from typing import Literal
    from pydantic import BaseModel, Field
    from app.routes.intelligence import TREND_METRICS

    class TrendArgs(BaseModel):
        team: str = Field(min_length=1, max_length=150)
        season: str | None = Field(default=None, max_length=24)
        competition: str | None = Field(default=None, max_length=160)
        metric: str = "points"
        window: int = Field(default=5, ge=2, le=15)
        venue: Literal["all", "home", "away"] = "all"

    if arguments.keys() - TrendArgs.model_fields.keys():
        raise HTTPException(422, "The planner supplied unsupported trend parameters.")
    result = TrendArgs(**arguments)
    if result.metric not in TREND_METRICS:
        raise HTTPException(422, "The requested trend metric is unavailable.")
    return {"dataset_id": dataset_id, **result.model_dump()}

def apply_tool(out, request, schema, name, args):
    from app.agent.heatmap_tools import TOOLS
    from app.agent.multi import safe_arguments
    item = Activity(number=len(out.activity) + 1, objective=out.query_purpose or request.question,
                    tool=name, status="running", arguments=safe_arguments(args))
    out.activity.append(item)
    before = perf_counter()
    try:
        result = run_tool(request.dataset_id, schema, name, args, request.clarification)
    except ToolClarification as exc:
        out.status = "clarification"
        out.answer = out.clarification_question = str(exc)
        out.clarification_options = exc.options
        item.status, item.error = "skipped", str(exc)
        return out
    except ValidationError as exc:
        missing = [str(error["loc"][0]).replace("_", " ") for error in exc.errors() if error["type"] == "missing"]
        if missing:
            out.status = "clarification"
            out.answer = out.clarification_question = "Please specify " + ", ".join(missing) + "."
        else:
            out.answer = "The planner supplied invalid analysis parameters. Try narrowing the request."
        item.status, item.error = ("skipped" if missing else "failed"), out.answer
        return out
    except UnsafeSQL as exc:
        out.answer = f"Query rejected. {exc}"
        item.status, item.error = "rejected", str(exc)
        return out
    except (duckdb.Error, QueryFailed, QuerySyntax, UnknownColumn):
        out.answer = "The tool could not complete the requested analysis. Check the dataset and narrow the question."
        item.status, item.error = "failed", out.answer
        return out
    except HTTPException as exc:
        out.status = "unsupported" if exc.status_code == 422 else "error"
        out.answer = str(exc.detail)
        item.status, item.error = ("rejected" if exc.status_code == 403 else "failed"), out.answer
        return out
    finally:
        item.duration_ms = round((perf_counter() - before) * 1000)
    item.status = "completed"
    item.observation = {"row_count": len(result["rows"]), "summary": result["summary"], "sql_queries": result.get("sql_queries", [])}
    out.status = "query"
    if name in TOOLS:
        item.observation["metrics"] = result.get("metrics", {})
    if name == "lineup":
        item.observation["metrics"] = result["metrics"]
        item.observation["position_coverage"] = result["preflight"]["coverage"]
    out.visualizations = result.get("visualizations", [])
    if out.visualizations:
        item.observation["generated_artifacts"] = [artifact["title"] for artifact in out.visualizations]
    out.query_purpose = result["title"]
    out.answer = result["summary"]
    out.analysis = {key: result.get(key) for key in (
        "analysis_type", "title", "calculation_method", "sql_queries", "filters", "metrics", "sample_size")}
    out.columns = result["columns"]
    out.rows = result["rows"][:500]
    out.row_count = len(out.rows)
    out.execution_time_ms = result["execution_time_ms"]
    out.limitations = result.get("limitations", [])
    out.workflow_steps.extend(result["workflow_steps"])
    from app.agent.schemas import Chart
    out.chart = Chart(type="table", title=result["title"]) if out.rows else None
    chart = result.get("chart")
    if chart:
        from app.agent.orchestrator import build_chart_spec
        from app.agent.schemas import Plan
        out.chart = build_chart_spec(Plan(status="query", intent=result["title"][:240], chart_type=chart["type"],
            chart_title=chart["title"], x_key=chart["x_key"], y_keys=chart["y_keys"]), out.columns, out.rows)
    if not out.rows:
        return out
    interpretation = Activity(number=len(out.activity) + 1, objective="Explain deterministic evidence",
                              tool="gemini_interpretation", status="running")
    out.activity.append(interpretation)
    before = perf_counter()
    try:
        interpreted = gemini_client.generate(prompts.EXPLAIN, {
            "question": request.question, "purpose": result["title"], "metrics": result.get("metrics"),
            "method": result["calculation_method"], "rows": out.rows[:25],
            "contains_all_returned_rows": len(out.rows) <= 25, "truncated_result": len(result["rows"]) > 500,
            "limitations": out.limitations,
        }, Interpretation)
        out.answer = interpreted.answer
        out.insights = interpreted.insights
        out.limitations.extend(interpreted.limitations)
        out.workflow_steps.append("Gemini interpreted the deterministic analysis")
        interpretation.status = "completed"
    except gemini_client.ModelUnavailable as exc:
        out.limitations.append(str(exc))
        interpretation.status, interpretation.error = "failed", str(exc)
        interpretation.fallback = "Retained the deterministic summary and results."
    finally:
        interpretation.duration_ms = round((perf_counter() - before) * 1000)
    return out
