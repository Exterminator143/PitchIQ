"""Execute and report a bounded sequence of real tool calls."""

import json
from time import perf_counter

import duckdb
from fastapi import HTTPException
from pydantic import ValidationError

from app.agent import gemini_client, prompts
from app.agent.schemas import Activity, Chart, Interpretation
from app.database.queries import QueryFailed, execute_readonly_query
from app.database.validator import QuerySyntax, UnknownColumn, UnsafeSQL, validate_sql
from app.safety import Safety, classify

MAX_SEQUENCE = 4
SQL_GUIDANCE = {"execute_readonly_query": "Provide a single SQL SELECT string in the sql field. Use for bounded dataset-specific questions."}

def sql_tool(dataset_id, schema, args):
    sql = args.get("sql")
    if list(args) != ["sql"] or not isinstance(sql, str) or len(sql) > 6000:
        raise HTTPException(422, "The SQL tool requires a single bounded query.")
    types = {table: {col["name"]: col["type"] for col in meta["columns"]}
             for table, meta in schema["tables"].items()}
    statement = validate_sql(sql, types)
    result = execute_readonly_query(dataset_id, statement)
    return {"title": "Read-only query", "summary": f"Returned {len(result['rows'])} rows.",
            "rows": result["rows"], "columns": result["columns"],
            "sql_queries": [{"sql": statement}], "calculation_method": "Validated SQL executed in DuckDB.",
            "limitations": ["Output exceeded the display limit."] if result["truncated"] else []}

def preview(result, count=5, budget=4400):
    rows = []
    for row in result.get("rows", [])[:count]:
        shortened = {key: value[:280] if isinstance(value, str) else value for key, value in list(row.items())[:14]}
        budget -= len(json.dumps(shortened, default=str))
        if budget < 0:
            break
        rows.append(shortened)
    return rows

def safe_arguments(args):
    try:
        data = json.loads(args) if isinstance(args, str) else args
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    visible = {"season", "team", "team_a", "team_b", "own_team", "home_team", "away_team", "category",
               "training_end", "recent_weight", "metric", "window", "venue", "competition", "player_id",
               "reference_team", "position", "formation", "minimum_minutes", "maximum_age", "match_id",
               "home_goals", "away_goals", "goals_only", "min_xg", "changes", "frame_id", "player_name"}
    safe = {key: value[:160] if isinstance(value, str) else value for key, value in data.items()
            if key in visible and isinstance(value, (str, int, float, bool, type(None)))}
    if isinstance(data.get("changes"), list):
        safe["changes"] = [{key: row[key] for key in ("match_id", "home_goals", "away_goals")
                            if type(row.get(key)) is int} for row in data["changes"][:12] if isinstance(row, dict)]
    return safe

def run_sequence(out, request, schema, plan):
    from app.agent.tools import ToolClarification, run_tool
    start = perf_counter()
    out.query_purpose = plan.intent
    successful = []
    scheduled = plan.steps[:MAX_SEQUENCE]
    if len({(step.tool_name, step.arguments) for step in scheduled}) < 2:
        out.answer = "The planner did not provide distinct tools for this goal. Try separating the requested analyses."
        return out
    waiting = False
    seen_sql = False
    for step in scheduled:
        item = Activity(number=len(out.activity) + 1, objective=step.objective,
                        tool=step.tool_name, status="running", arguments=safe_arguments(step.arguments))
        out.activity.append(item)
        if waiting:
            item.status = "skipped"
            item.error = "Waiting for the user's clarification."
            continue
        if classify(step.tool_name) is not Safety.READ_ONLY:
            item.status = "rejected"
            item.error = "Outside the read-only analytical tool policy."
            continue
        if step.tool_name == "execute_readonly_query" and seen_sql:
            item.status = "skipped"
            item.error = "The execution plan allows one SQL tool call."
            continue
        seen_sql |= step.tool_name == "execute_readonly_query"
        before = perf_counter()
        try:
            result = run_tool(request.dataset_id, schema, step.tool_name, step.arguments, request.clarification)
            successful.append((item, result))
            item.status = "completed"
            out.visualizations.extend(result.get("visualizations", []))
            item.observation = {"title": result["title"], "summary": result["summary"],
                                "row_count": len(result["rows"]), "sample": preview(result),
                                "metrics": result.get("metrics") or {}, "sql_queries": result.get("sql_queries", []),
                                "method": result.get("calculation_method", ""),
                                "generated_artifacts": [artifact["title"] for artifact in result.get("visualizations", [])]}
        except ToolClarification as exc:
            item.status = "skipped"
            item.error = str(exc)
            waiting = True
            out.clarification_question, out.clarification_options = str(exc), exc.options
        except UnsafeSQL as exc:
            item.status, item.error = "rejected", str(exc)
        except ValidationError as exc:
            missing = [str(error["loc"][0]).replace("_", " ") for error in exc.errors() if error["type"] == "missing"]
            if missing:
                waiting = True
                item.status = "skipped"
                item.error = out.clarification_question = "Please specify " + ", ".join(missing) + "."
            else:
                item.status, item.error = "failed", "The tool parameters did not pass validation."
        except HTTPException as exc:
            item.status, item.error = ("rejected" if exc.status_code == 403 else "failed"), str(exc.detail)
        except (duckdb.Error, QueryFailed, QuerySyntax, UnknownColumn):
            item.status, item.error = "failed", "The tool could not read or calculate the requested result."
        finally:
            item.duration_ms = round((perf_counter() - before) * 1000)
    out.execution_time_ms = round((perf_counter() - start) * 1000)
    if not successful:
        out.status = "clarification" if waiting else "error"
        out.answer = out.clarification_question or "No analytical steps completed. Review Agent Activity and narrow the request."
        return out
    out.status = "clarification" if waiting else "query"
    out.rows = [dict(tool=item.tool, finding=result["summary"], rows=len(result["rows"])) for item, result in successful]
    out.columns, out.row_count = ["tool", "finding", "rows"], len(out.rows)
    out.chart = Chart(type="table", title="Completed analytical steps")
    out.analysis = {"analysis_type": "execution_plan", "title": plan.intent,
                    "calculation_method": "Tools were invoked in plan order. Each step records its own method and evidence.",
                    "sql_queries": [entry for _, result in successful for entry in result.get("sql_queries", [])]}
    out.workflow_steps.append(f"Completed {len(successful)} of {len(scheduled)} analytical steps")
    out.limitations = list(dict.fromkeys(message for _, result in successful for message in result.get("limitations", [])))
    problems = [item for item in out.activity if item.status != "completed" and item.tool not in {"inspect_dataset", "gemini_planner"}]
    if problems:
        out.limitations.append("Partial result: one or more planned steps did not complete. See Agent Activity.")
    out.answer = " ".join(result["summary"] for _, result in successful)
    if waiting:
        out.answer += " " + out.clarification_question
        return out
    before = perf_counter()
    try:
        interpretation = gemini_client.generate(prompts.EXPLAIN +
            " Synthesize only completed tools. Identify any requested step that failed and do not fill its evidence gap.", {
                "question": request.question, "purpose": plan.intent,
                "completed_tools": [{"tool": item.tool, "objective": item.objective, "summary": result["summary"],
                    "metrics": result.get("metrics"), "rows": preview(result, 12),
                    "returned_count": len(result["rows"]), "method": result.get("calculation_method")}
                    for item, result in successful],
                "incomplete_steps": [{"tool": item.tool, "error": item.error} for item in problems],
            }, Interpretation)
        out.answer = interpretation.answer
        out.insights = interpretation.insights
        out.limitations.extend(interpretation.limitations)
        out.workflow_steps.append("Gemini synthesized evidence from completed tools")
        status, error, fallback = "completed", None, None
    except gemini_client.ModelUnavailable as exc:
        out.limitations.append(str(exc))
        status, error, fallback = "failed", str(exc), "Retained calculated summaries and observed tool results."
    out.activity.append(Activity(number=len(out.activity) + 1, objective="Synthesize verified results",
        tool="gemini_interpretation", status=status, error=error, fallback=fallback,
        duration_ms=round((perf_counter() - before) * 1000), observation={"observations_used": len(successful)}))
    return out

