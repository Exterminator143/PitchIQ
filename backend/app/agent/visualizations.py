"""Whitelisted visual analyses using bounded read-only queries."""
from typing import Literal
from time import perf_counter
import json

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.database.connection import dataset_path, open_readonly
from app.database.queries import metadata, records
from app.routes.intelligence import envelope

KINDS = {
    "list_available_matches": "List recorded matches; no arguments.",
    "generate_player_heatmap": "Player action starts; provide match_id and player_id or exact player_name. Team is optional.",
    "generate_team_heatmap": "Team action starts; provide match_id and team.",
    "generate_shot_map": "Recorded shots; provide match_id and optional team.",
    "generate_goal_map": "Recorded goals; provide match_id and optional team.",
    "generate_pass_map": "Completed passes; provide match_id and team, optionally player.",
    "generate_passing_network": "Completed passer–recipient pairs; provide match_id and team.",
    "generate_average_position_map": "Average recorded action locations; provide match_id and team.",
    "generate_formation_map": "Provider's starting formation and registered positions; provide match_id and team.",
    "generate_defensive_map": "Recorded defensive actions; provide match_id and team.",
    "generate_carry_map": "Recorded carry paths; provide match_id and team.",
    "generate_xg_timeline": "Cumulative source xG; provide match_id and optional team.",
    "generate_goals_chart": "Goals grouped by team in a recorded match; provide match_id.",
    "generate_player_comparison_chart": "Compare two players' recorded event metrics in one match; provide match_id and player_ids or exact player_names (two).",
    "generate_radar_chart": "Compare two players by within-pair scaled event metrics; same arguments as player comparison.",
    "generate_scouting_report": "Recorded match statistics for one player; provide match_id and player_id or player_name. Match sample, no per-90.",
    "generate_tracking_visualization": "Plot one frame from the selected tracking sample; optional frame_id.",
}

class VisualArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    match_id: str | None = Field(default=None, max_length=100)
    team: str | None = Field(default=None, max_length=150)
    player_id: str | None = Field(default=None, max_length=100)
    player_name: str | None = Field(default=None, max_length=150)
    player_ids: list[str] = Field(default_factory=list, max_length=2)
    player_names: list[str] = Field(default_factory=list, max_length=2)
    frame_id: int | None = Field(default=None, ge=0)

def registry(schema):
    tables = schema["tables"]
    if "tracking_frames" in tables:
        return {"generate_tracking_visualization": KINDS["generate_tracking_visualization"]}
    if "shots" not in tables and "events" not in tables:
        return {}
    names = {"list_available_matches"}
    if "shots" in tables:
        names |= {"generate_shot_map", "generate_goal_map", "generate_xg_timeline", "generate_goals_chart"}
    names |= {name for name, required_table in {
        "generate_pass_map": "passes", "generate_passing_network": "passes",
        "generate_average_position_map": "events", "generate_formation_map": "lineups",
        "generate_defensive_map": "defensive_actions", "generate_carry_map": "carries",
        "generate_player_comparison_chart": "events", "generate_radar_chart": "events",
        "generate_scouting_report": "events",
    }.items() if required_table in tables}
    from app.agent.heatmap_tools import TOOLS
    required = {"generate_defensive_heatmap": "defensive_actions", "generate_passing_heatmap": "passes",
                "generate_player_heatmap": "events"}
    return {**{name: KINDS[name] for name in KINDS if name in names},
            **{name: description for name, description in TOOLS.items()
               if name not in required or required[name] in tables}}

def catalog(con, info):
    if "event_matches" in info["tables"]:
        sql = """SELECT match_id, match_date, competition, season, home_team, away_team,
                 concat_ws(' vs ', home_team, away_team) AS title FROM event_matches
                 ORDER BY match_date, match_id LIMIT 50"""
    else:
        table = "events" if "events" in info["tables"] else "shots"
        sql = f"""SELECT match_id, competition, season,
                   CASE WHEN count(DISTINCT team) = 2 THEN string_agg(DISTINCT team, ' vs ' ORDER BY team) END AS title
                   FROM {table} GROUP BY match_id, competition, season ORDER BY match_id LIMIT 50"""
    return sql, records(con, sql)


def planner_context(dataset_id, schema, question):
    if not registry(schema):
        return {}
    with open_readonly(dataset_path(dataset_id)) as con:
        if "tracking_frames" in schema["tables"]:
            return {"tracking_sample": schema["name"]}
        _, matches = catalog(con, schema)
        out = {"available_matches": matches}
        player_table = next((name for name in ("players", "events", "shots")
                             if {"player_id", "player_name"} <= {col["name"] for col in schema["tables"].get(name, {}).get("columns", [])}), None)
        if player_table:
            terms = [word.strip(".,!?").lower() for word in question.split()[:35] if len(word.strip(".,!?")) > 3]
            out["matching_event_players"] = records(con, f"""SELECT DISTINCT player_id, player_name FROM {player_table}
              WHERE EXISTS (SELECT 1 FROM UNNEST(?::VARCHAR[]) words(term) WHERE CONTAINS(lower(player_name), term))
              AND player_id IS NOT NULL AND player_name IS NOT NULL ORDER BY player_name LIMIT 20""", [terms])
        return out

def resolve_player(con, table, match, player_id, player_name):
    if player_id or player_name:
        sql = f"""SELECT DISTINCT player_id, player_name FROM {table} WHERE match_id = ? AND player_id IS NOT NULL
                  AND (? IS NULL OR player_id = ?) AND (? IS NULL OR lower(player_name) = lower(?)) LIMIT 20"""
        candidates = records(con, sql, [match, player_id, player_id, player_name, player_name])
        if len({row["player_id"] for row in candidates}) == 1:
            return candidates[0]["player_id"]
        if candidates:
            from app.agent.tools import ToolClarification
            raise ToolClarification("Which recorded player did you mean?", [f"{r['player_name']} ({r['player_id']})" for r in candidates])
        names = records(con, f"""SELECT DISTINCT player_name FROM {table}
            WHERE match_id = ? AND player_name IS NOT NULL ORDER BY player_name LIMIT 8""", [match])
        raise HTTPException(422, "Player unavailable in that match. Recorded players include " +
                            ", ".join(r["player_name"] for r in names) + ".")
    return None

def run_visualization(dataset_id, schema, name, args):
    from app.agent.tools import ToolClarification
    if name not in registry(schema) and not (name in {"generate_team_heatmap", "generate_player_heatmap"} and "events" in schema["tables"]):
        raise HTTPException(422, "This visualization requires a compatible event or tracking dataset.")
    a = VisualArgs.model_validate(args)
    start = perf_counter()
    sql_queries = []
    with open_readonly(dataset_path(dataset_id)) as con:
        source = metadata(con)
        def query(sql, args=None):
            sql_queries.append({"sql": sql, "parameters": args or []})
            return records(con, sql, args)

        title = name.removeprefix("generate_").replace("_", " ").capitalize()
        method = ""
        kind = "table"
        chart = None
        match_label = ""
        scope = None
        metrics = {}
        if name == "generate_tracking_visualization":
            index = query("SELECT MIN(frame_id) AS frame, COUNT(DISTINCT frame_id) AS frames FROM tracking_frames")[0]
            frame = a.frame_id if a.frame_id is not None else index["frame"]
            rows = query("""SELECT frame_id, period, timestamp_seconds, side, entity_id, x_source*120 AS x, y_source*80 AS y
                FROM tracking_frames WHERE frame_id = ?
                AND x_source BETWEEN 0 AND 1 AND y_source BETWEEN 0 AND 1 ORDER BY side, entity_id LIMIT 100""", [frame])
            title = f"{source['name']} · frame {frame}"
            kind = "points"
            method = f"One recorded position frame from a {index['frames']}-frame sample. Blue home, gold away, white ball."
            metrics = {"sample_frames": index["frames"], "sampling_hz": source.get("sampling_hz")}
        else:
            lookup, matches = catalog(con, source)
            sql_queries.append({"sql": lookup, "parameters": []})
            if name == "list_available_matches":
                rows = matches
                method = "Available fixtures in the selected database."
            else:
                match = next((row for row in matches if str(row["match_id"]) == a.match_id), None)
                if not match and not a.match_id and len(matches) == 1:
                    match = matches[0]
                if not match:
                    options = [f"{r.get('home_team', '')} vs {r.get('away_team', '')} · {r['match_id']}" for r in matches[:5]]
                    raise ToolClarification("Choose a recorded match.", options)
                key = str(match["match_id"])
                scope = match
                match_label = match.get("title") or "Recorded match"
                if a.team:
                    table_for_teams = "events" if "events" in source["tables"] else "shots"
                    teams = query(f"SELECT DISTINCT team FROM {table_for_teams} WHERE match_id = ? ORDER BY team", [key])
                    canonical = next((t["team"] for t in teams if t["team"].casefold() == a.team.casefold()), None)
                    if canonical is None:
                        raise HTTPException(422, "Available teams: " + ", ".join(t["team"] for t in teams))
                    a.team = canonical
                shot_kinds = {"generate_shot_map", "generate_goal_map", "generate_xg_timeline", "generate_goals_chart"}
                table = "shots" if name in shot_kinds else "events"
                player = resolve_player(con, table, key, a.player_id, a.player_name)
                filters = "match_id = ? AND (period IS NULL OR period < 5) AND (? IS NULL OR team = ?) AND (? IS NULL OR player_id = ?)"
                params = [key, a.team, a.team, player, player]
                bounds = " AND x BETWEEN 0 AND 120 AND y BETWEEN 0 AND 80"
                if name in {"generate_shot_map", "generate_goal_map"}:
                    goal = " AND outcome = 'Goal'" if name.endswith("goal_map") else ""
                    rows = query(f"""SELECT shot_id, player_name, team, minute, x, y, outcome, xg FROM shots
                        WHERE {filters}{bounds}{goal} ORDER BY minute, shot_id LIMIT 500""", params)
                    kind, method = "points", "Recorded StatsBomb-oriented shot origins. Gold marks a goal; marker radius uses recorded xG when available. Shootouts excluded."
                elif name == "generate_xg_timeline":
                    chart = {"type": "line", "x_key": "minute", "y_keys": []}
                    groups = query(f"""SELECT team, minute, SUM(xg) AS xg, COUNT(xg) AS recorded FROM shots
                      WHERE {filters} GROUP BY team,minute ORDER BY minute,team LIMIT 500""", params)
                    cumulative, rows = {}, []
                    for minute in sorted({row["minute"] for row in groups}):
                        for row in groups:
                            if row["minute"] == minute and row["recorded"]:
                                cumulative[row["team"]] = cumulative.get(row["team"], 0) + row["xg"]
                        rows.append({"minute": minute, **{team: round(value, 6) for team, value in cumulative.items()}})
                    chart["y_keys"] = list(cumulative)
                    rows = [{"minute": row["minute"], **{team: row.get(team) for team in cumulative}} for row in rows] if cumulative else []
                    metrics = {"shots_with_xg": sum(row["recorded"] for row in groups), "final_xg": {team: round(value, 6) for team, value in cumulative.items()}}
                    kind, method = "chart", "Cumulative recorded xG per team by match minute. Rows without source xG are excluded; shootouts excluded."
                elif name == "generate_goals_chart":
                    rows = query(f"SELECT team, COUNT(*) FILTER (WHERE outcome='Goal') AS goals FROM shots WHERE {filters} GROUP BY team ORDER BY team", params)
                    chart = {"type": "bar", "x_key": "team", "y_keys": ["goals"]}
                    kind, method = "chart", "Goals tagged in the shot feed. Shootout and own goals outside the shot feed are excluded."
                elif name in {"generate_player_comparison_chart", "generate_radar_chart", "generate_scouting_report"}:
                    ids = [resolve_player(con, "events", key, value, None) for value in a.player_ids]
                    ids += [resolve_player(con, "events", key, None, value) for value in a.player_names]
                    ids = list(dict.fromkeys(ids or ([player] if player else [])))
                    required = 1 if name == "generate_scouting_report" else 2
                    if len(ids) != required:
                        raise ToolClarification(f"Choose {required} recorded player(s) in this match.", [])
                    comparison = query("""SELECT player_id, MAX(player_name) AS player,
                        COUNT(*) FILTER (WHERE event_type='Pass') AS passes,
                        COUNT(*) FILTER (WHERE event_type='Carry') AS carries,
                        COUNT(*) FILTER (WHERE event_type='Shot') AS shots
                        FROM events WHERE match_id=? AND period<5 AND player_id IN (SELECT UNNEST(?::VARCHAR[]))
                        GROUP BY player_id ORDER BY player_id""", [key, ids])
                    metrics["recorded_player_totals"] = comparison
                    if required == 2 and len(comparison) == 2:
                        fields = ("passes", "carries", "shots")
                        names = [row["player"] + " (" + row["player_id"] + ")" for row in comparison]
                        rows = []
                        for metric in fields:
                            values = [row[metric] for row in comparison]
                            if name == "generate_radar_chart":
                                values = [round(v * 100 / max(values), 2) if max(values) else 0 for v in values]
                            rows.append({"metric": metric, **dict(zip(names, values))})
                        chart = {"type": "radar" if name == "generate_radar_chart" else "bar", "x_key": "metric", "y_keys": names}
                        kind = "chart"
                    else:
                        rows = comparison
                    method = "Recorded match event counts; no playing-time or per-90 claims." + (" Radar axes use percent of this pair's larger observed count." if name.endswith("radar_chart") else "")
                elif name == "generate_formation_map":
                    if not a.team:
                        raise ToolClarification("Choose a team for the starting formation.", [match.get("home_team", ""), match.get("away_team", "")])
                    rows = query("""SELECT team, timestamp, formation FROM events WHERE match_id=? AND team=?
                        AND event_type='Starting XI' AND formation IS NOT NULL LIMIT 1""", [key, a.team])
                    if rows and "lineups" in source["tables"]:
                        formation = rows[0]["formation"]
                        lineup = query("""SELECT player_name, jersey_number, positions_json FROM lineups
                            WHERE match_id=? AND team=? ORDER BY jersey_number LIMIT 40""", [key, a.team])
                        # Display slots represent listed roles, not measured positions.
                        role_lines = [
                            {1: 40},
                            {2: 66, 3: 52, 4: 40, 5: 28, 6: 14},
                            {7: 70, 8: 55, 9: 40, 10: 25, 11: 10},
                            {12: 66, 13: 52, 14: 40, 15: 28, 16: 14},
                            {17: 70, 18: 55, 19: 40, 20: 25, 21: 10},
                            {22: 68, 23: 55, 24: 40, 25: 25},
                        ]
                        starters = []
                        for entry in lineup:
                            for pos in json.loads(entry.pop("positions_json") or "[]"):
                                if pos.get("start_reason") != "Starting XI":
                                    continue
                                slot = pos.get("position_id")
                                for x, line in zip((10, 30, 46, 63, 82, 104), role_lines):
                                    if slot in line:
                                        starters.append({**entry, "x": x, "y": line[slot],
                                                         "position": pos.get("position"), "formation": formation})
                                break
                        if len(starters) == 11:
                            rows, kind = starters, "points"
                    method = "Provider-coded starting formation. Any pitch markers represent schematic role slots and carry no tracking or inferred tactical-shape claims."
                else:
                    if not a.team and name != "generate_player_heatmap":
                        raise ToolClarification("Choose a team for this map.", [match.get("home_team", ""), match.get("away_team", "")])
                    if name == "generate_player_heatmap" and not player:
                        raise ToolClarification("Which player should the heatmap show?", [])
                    if name.endswith("heatmap"):
                        rows = query(f"""SELECT FLOOR(LEAST(x,119.999)/10)*10 AS x,
                            FLOOR(LEAST(y,79.999)/10)*10 AS y, COUNT(*) AS actions
                            FROM events WHERE {filters}{bounds} GROUP BY ALL ORDER BY x,y""", params)
                        kind, method = "heat", "Starts of recorded actions in ten-unit bins. Brighter bins contain more actions."
                        metrics = {"recorded_actions": sum(row["actions"] for row in rows)}
                    elif name == "generate_average_position_map":
                        rows = query(f"""SELECT player_id, MAX(player_name) AS player_name, AVG(x) AS x, AVG(y) AS y,
                            COUNT(*) AS actions FROM events WHERE {filters}{bounds} AND player_id IS NOT NULL
                            GROUP BY player_id ORDER BY actions DESC,player_id LIMIT 40""", params)
                        kind, method = "points", "Mean starts of recorded actions per player. These are event averages, not physical tracking positions."
                    elif name == "generate_passing_network":
                        rows = query(f"""SELECT player_id, recipient_id, MAX(player_name) AS passer,
                            MAX(recipient_name) AS recipient, AVG(x) AS x, AVG(y) AS y, AVG(end_x) AS end_x,
                            AVG(end_y) AS end_y, COUNT(*) AS passes FROM passes WHERE {filters}{bounds}
                            AND outcome IS NULL AND end_x BETWEEN 0 AND 120 AND end_y BETWEEN 0 AND 80
                            AND player_id IS NOT NULL AND recipient_id IS NOT NULL
                            GROUP BY player_id,recipient_id ORDER BY passes DESC,player_id,recipient_id LIMIT 40""", params)
                        kind, method = "links", "Up to 40 most frequent completed passer–recipient pairs. Lines connect their mean origin and destination."
                    else:
                        source_table = {"generate_pass_map": "passes", "generate_carry_map": "carries", "generate_defensive_map": "defensive_actions"}[name]
                        suffix = " AND outcome IS NULL" if source_table == "passes" else ""
                        rows = query(f"""SELECT event_id, player_name, event_type, minute, x, y, end_x, end_y FROM {source_table}
                            WHERE {filters}{bounds}{suffix} ORDER BY minute,event_id LIMIT 500""", params)
                        kind = "points" if source_table == "defensive_actions" else "links"
                        method = "Up to 500 recorded match actions in chronological order. Lines use source endpoints within the pitch."
                display_player = a.player_name
                if player and not display_player:
                    display_player = query(f"SELECT MAX(player_name) AS player FROM {table} WHERE match_id=? AND player_id=?", [key, player])[0]["player"]
                title = f"{title} · {display_player or a.team or match_label}"
        if chart and chart.get("y_keys"):
            chart["title"] = title
        else:
            chart = None
        artifact = {"kind": kind, "title": title, "rows": rows, "chart": chart, "method": method,
                    "source": source["source"], "match": match_label, "scope": scope,
                    "context": {"name": name, "arguments": a.model_dump(exclude_none=True)}, "metrics": metrics}
        if kind in {"heat", "points", "links", "chart"} and rows:
            from app.agent.raster import render_png
            try:
                artifact["png"] = render_png(artifact)
            except (OSError, ValueError):
                artifact["png"] = None
    return envelope(start, name, title, source, scope["season"] if scope else None, rows, sql_queries, method,
                    summary=f"{title}: {len(rows)} returned observations.", metrics=metrics, chart=chart,
                    visualizations=[artifact] if rows else [],
                    limitations=["Analysis covers only the selected imported sample."])
