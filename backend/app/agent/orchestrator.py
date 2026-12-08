from time import perf_counter

from app.agent import gemini_client, prompts
from app.agent.multi import SQL_GUIDANCE, run_sequence
from app.agent.visualizations import registry, planner_context
from app.agent.tools import DESCRIPTIONS, apply_tool, player_names, tool_scope
from app.agent.metrics import METRICS, resolve_metric
from app.agent.schemas import Activity, Chart, Interpretation, Plan, Response
from app.database.connection import dataset_path, open_readonly
from app.database.queries import QueryFailed, execute_readonly_query, inspect_schema
from app.database.validator import QuerySyntax, UnknownColumn, UnsafeSQL, validate_sql

def build_chart_spec(plan, columns, rows):
    fallback = Chart(type="table", title=plan.chart_title or "Query results")
    if not rows or plan.chart_type in {"table", "none"}:
        return fallback if rows else None
    if plan.x_key not in columns or not plan.y_keys or len(set(plan.y_keys)) != len(plan.y_keys):
        return fallback
    if plan.x_key in plan.y_keys or any(not isinstance(row[plan.x_key], (str, int, float)) for row in rows):
        return fallback
    for key in plan.y_keys:
        if key not in columns:
            return fallback
        values = [row[key] for row in rows if row[key] is not None]
        if not values or any(type(value) not in (int, float) for value in values):
            return fallback
    if plan.chart_type == "pie":
        if len(plan.y_keys) != 1 or len(rows) > 8:
            return fallback
        values = [row[plan.y_keys[0]] for row in rows]
        if any(value is None or value < 0 for value in values) or not sum(values):
            return fallback
    if len(rows) > 100 or (plan.chart_type == "radar" and len(rows) < 3):
        return fallback
    return Chart(type=plan.chart_type, title=plan.chart_title or "Query results", x_key=plan.x_key, y_keys=plan.y_keys)

def explain_results(question, plan, result, metrics, coverage):
    sample = []
    remaining = 28000
    for row in result["rows"][:40]:
        remaining -= len(str(row))
        if remaining < 0:
            break
        sample.append(row)
    return gemini_client.generate(prompts.EXPLAIN, {
        "question": question, "purpose": plan.intent, "sql": result["sql"],
        "rows": sample, "returned_count": len(result["rows"]), "rows_in_prompt": len(sample),
        "contains_all_returned_rows": len(sample) == len(result["rows"]),
        "truncated_result": result["truncated"], "metrics": metrics, "dataset_wide_coverage": coverage,
    }, Interpretation)

def ask(request):
    started = perf_counter()
    with open_readonly(dataset_path(request.dataset_id)) as con:
        schema = inspect_schema(con)
        teams = []
        if schema["football"]:
            cols = {col["name"] for col in schema["tables"]["team_season_stats"]["columns"]}
            team_scope = "competition, season, team" if "competition" in cols else "season, team"
            teams = con.execute(f"SELECT DISTINCT {team_scope} FROM team_season_stats ORDER BY {team_scope} LIMIT 250").fetchall()
    source = {key: schema[key] for key in ("id", "name", "source")}
    out = Response(status="error", goal=request.question, data_source=source, workflow_steps=["Inspected the selected dataset schema"])
    out.activity.append(Activity(number=1, objective="Inspect the selected dataset", tool="inspect_dataset", status="completed",
        observation={"tables": list(schema["tables"]), "rows": schema.get("input_rows"), "dataset": source["name"]},
        duration_ms=round((perf_counter() - started) * 1000)))
    if request.analysis_context:
        return apply_tool(out, request, schema, request.analysis_context.name, request.analysis_context.arguments)
    history = [turn.model_dump() for turn in request.history if turn.dataset_id == request.dataset_id]
    payload = {"question": request.question, "clarification": request.clarification,
               "history": history, "tables": schema["tables"], "metrics": schema["metrics"], "teams": teams,
               "tool_registry": {**DESCRIPTIONS.get(tool_scope(schema), {}), **SQL_GUIDANCE, **registry(schema)},
               **planner_context(request.dataset_id, schema, request.question),
               "matching_players": player_names(request.dataset_id, schema, request.question)}
    from app.default_datasets import initialization
    from app.seed_datasets import FILES
    sample_names = {entry[0] for entry in FILES.values()}
    alternatives = {job["id"]: {"id": job["id"], "name": job["name"]}
                    for job in initialization.status()["datasets"]
                    if job["status"] == "ready" and job["name"] in sample_names and job["id"] != request.dataset_id}
    if alternatives:
        payload["other_sample_datasets"] = list(alternatives.values())
    types = {table: {column["name"]: column["type"] for column in meta["columns"]}
             for table, meta in schema["tables"].items()}
    for attempt in range(2):
        before = perf_counter()
        planning = Activity(number=len(out.activity) + 1, objective="Repair a recoverable SQL plan" if attempt else "Plan the requested analysis",
                            tool="gemini_planner", status="running")
        out.activity.append(planning)
        try:
            plan = gemini_client.generate(prompts.PLANNER, payload, Plan)
        except gemini_client.ModelUnavailable as exc:
            planning.status = "failed"
            planning.error = out.answer = str(exc)
            return out
        finally:
            planning.duration_ms = round((perf_counter() - before) * 1000)
        planning.status = "completed"
        planning.observation = {"proposed_outcome": plan.status, "objective": plan.intent,
                                "proposed_steps": [{"tool": step.tool_name, "objective": step.objective} for step in plan.steps]}
        out.query_purpose = plan.intent
        out.limitations = list(dict.fromkeys(plan.limitations + plan.assumptions))
        if plan.status == "multi_tool":
            return run_sequence(out, request, schema, plan)
        if plan.status == "tool":
            return apply_tool(out, request, schema, plan.tool_name, plan.tool_arguments)
        if plan.status == "clarification":
            if not plan.clarification_question.strip():
                out.answer = "The planner returned an incomplete clarification. Try rephrasing."
                return out
            out.status = "clarification"
            out.clarification_question = plan.clarification_question
            out.clarification_options = list(dict.fromkeys(option.strip() for option in plan.clarification_options if option.strip()))
            out.answer = plan.clarification_question
            out.workflow_steps.append("Identified a decision that needs clarification")
            return out
        if plan.status == "unsupported":
            out.status = "unsupported"
            out.recommended_dataset = alternatives.get(plan.recommended_dataset_id)
            out.answer = plan.limitations[0] if plan.limitations else plan.intent
            out.workflow_steps.append("Checked data availability")
            return out
        codes = [resolve_metric(name) for name in plan.required_metrics] if schema["football"] else []
        if any(not code or not schema["metrics"][code]["available"] for code in codes):
            out.status = "unsupported"
            out.answer = "The requested football metric cannot be calculated from the selected dataset."
            out.limitations += [name for name, code in zip(plan.required_metrics, codes) if not code or not schema["metrics"][code]["available"]]
            return out
        if any(table not in types for table in plan.relevant_tables):
            out.answer = "The plan referenced a table outside the selected dataset."
            return out
        execution = Activity(number=len(out.activity) + 1, objective=plan.intent,
                             tool="execute_readonly_query", status="running")
        out.activity.append(execution)
        before = perf_counter()
        try:
            sql = validate_sql(plan.sql, types)
            out.workflow_steps.append("Validated a single read-only SQL statement")
            result = execute_readonly_query(request.dataset_id, sql)
            execution.status = "completed"
            execution.observation = {"sql_queries": [{"sql": sql}], "row_count": len(result["rows"])}
            break
        except UnsafeSQL as exc:
            execution.status, execution.error = "rejected", str(exc)
            out.answer = f"Query rejected. {exc}"
            out.workflow_steps.append("Blocked SQL before execution")
            return out
        except (QueryFailed, QuerySyntax, UnknownColumn) as exc:
            execution.status, execution.error = "failed", "SQL validation or execution did not complete."
            if not attempt and (not isinstance(exc, QueryFailed) or exc.recoverable):
                execution.fallback = "Request one SQL syntax or schema repair."
                payload.update(rejected_sql=plan.sql, repair_reason="Correct unresolved column references or invalid SELECT syntax.")
                out.workflow_steps.append("Requested one schema or syntax repair")
                continue
            out.answer = "The query could not complete within the analytics limits. Try narrowing the question."
            return out
        finally:
            execution.duration_ms = round((perf_counter() - before) * 1000)
    out.status = "query"
    out.sql = result["sql"] = sql
    out.rows = result["rows"]
    out.columns = result["columns"]
    out.row_count = len(out.rows)
    out.execution_time_ms = result["execution_time_ms"]
    out.workflow_steps.append("Executed SQL in the isolated read-only worker")
    out.selected_metrics = [METRICS[code].label for code in codes]
    for code in codes:
        recorded = schema["coverage"][f"{code}_coverage"]
        total = schema["coverage"]["team_matches"]
        out.coverage[METRICS[code].label] = {"recorded": recorded, "total": total, "scope": "Dataset-wide team matches"}
        if recorded < total:
            out.limitations.append(f"{METRICS[code].label} has inputs in {recorded:,} of {total:,} team matches across the dataset.")
    out.workflow_steps.append("Checked coverage and result shape")
    if result["truncated"]:
        out.limitations.append("The result exceeded the display limit. Narrow the query to retrieve a smaller result.")
    if not out.rows:
        out.answer = "No rows matched the query."
        return out
    out.chart = build_chart_spec(plan, out.columns, out.rows)
    explanation = Activity(number=len(out.activity) + 1, objective="Explain observed rows", tool="gemini_interpretation", status="running")
    out.activity.append(explanation)
    before = perf_counter()
    try:
        explained = explain_results(request.question, plan, result, {code: schema["metrics"][code] for code in codes}, out.coverage)
        out.answer = explained.answer
        out.insights = explained.insights + ([f"Football interpretation — {explained.interpretation}"] if explained.interpretation else [])
        out.limitations.extend(explained.limitations)
        out.workflow_steps.append("Interpreted the returned evidence with Gemini")
        explanation.status = "completed"
        explanation.observation = {"row_count": out.row_count}
    except gemini_client.ModelUnavailable as exc:
        out.answer = f"The query returned {out.row_count} rows. The chart and table show the recorded results."
        out.limitations.append(str(exc))
        explanation.status, explanation.error = "failed", str(exc)
        explanation.fallback = "Retained the executed SQL and observed rows."
    finally:
        explanation.duration_ms = round((perf_counter() - before) * 1000)
    return out

