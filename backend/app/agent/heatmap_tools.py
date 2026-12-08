"""Typed orchestration entry points for heatmap and spatial-zone analysis."""
from time import perf_counter

from fastapi import HTTPException

from app import heatmaps
from app.routes.intelligence import envelope

SCOPE = "Provide match_id from available matches; optional team, player_id, or exact player_name. "
OPTIONS = (
    "Optional layer (activity, attack, defence, pass_origin, pass_destination, shots, xg, carries, touches, average_positions), "
    "half (all/first/second/extra), start_minute, end_minute, include_shootouts (false by default), "
    "render_mode (smooth by default, contours, grid), smoothing (0 to 12 pitch units), bin_size (5/10/20 for grid), "
    "normalization (count/percent/density/per90), palette (inferno/turbo), orientation (horizontal/vertical), opacity (0.1 to 1)."
)
TOOLS = {
    "inspect_event_dataset": "List available matches, heatmap layers and source coverage. Optional match_id.",
    "generate_player_heatmap": SCOPE + "Requires a recorded player. " + OPTIONS,
    "generate_team_heatmap": SCOPE + OPTIONS,
    "generate_defensive_heatmap": SCOPE + "Render defensive actions.",
    "generate_passing_heatmap": SCOPE + "Use layer pass_origin or pass_destination.",
    "generate_xg_heatmap": SCOPE + "Render recorded xG weighted bins.",
    "compare_heatmaps": "Provide first and second objects, each with match_id and scope/filters. Use identical display, normalization and shootout settings for both. For half comparison use half first and second.",
    "calculate_pitch_zone_statistics": SCOPE + OPTIONS,
    "generate_tactical_report": SCOPE + "Generate a heatmap and documented zone statistics. " + OPTIONS,
}

DEFAULTS = {"generate_defensive_heatmap": "defence", "generate_passing_heatmap": "pass_origin",
            "generate_xg_heatmap": "xg"}


def scoped(dataset_id, arguments, clarification=None):
    from app.agent.tools import ToolClarification
    args = dict(arguments)
    player_name = args.pop("player_name", None)
    match = args.get("match_id")
    if any(value is not None and not isinstance(value, str) for value in (player_name, match, args.get("team"))):
        raise HTTPException(422, "Specify recorded players, teams, and match IDs as text.")
    if not match:
        matches = [row for row in heatmaps.options(dataset_id)["matches"]
                   if all(not args.get(key) or row[key] == args[key] for key in ("competition", "season"))]
        if not matches:
            raise HTTPException(422, "No recorded matches fit the selected competition and season.")
        labels = {f"{row.get('title') or 'Recorded match'} ({row.get('match_date') or row.get('season') or 'undated'}, fixture {index})":
                  str(row["match_id"]) for index, row in enumerate(matches[:12], 1)}
        if clarification in labels:
            match = labels[clarification]
        elif len(matches) == 1:
            match = str(matches[0]["match_id"])
        else:
            raise ToolClarification("Which recorded match should the heatmap use?", list(labels))
        args["match_id"] = match
    if player_name:
        choices = heatmaps.options(dataset_id, match)["selections"]
        ids = {str(row["player_id"]) for row in choices if row["player_id"] is not None and row["player_name"]
               and row["player_name"].casefold() == player_name.casefold()
               and (not args.get("team") or args["team"].casefold() == row["team"].casefold())}
        if len(ids) != 1:
            raise ToolClarification("Choose a recorded player from the match.", [
                f"{row['player_name']} ({row['player_id']})" for row in choices if row["player_name"]][:12])
        args.setdefault("player_id", ids.pop())
    return args


def run(dataset_id, name, arguments, clarification):
    from app.agent.tools import ToolClarification
    if name == "inspect_event_dataset":
        if arguments.keys() - {"match_id"} or (arguments.get("match_id") is not None and not isinstance(arguments["match_id"], str)):
            raise HTTPException(422, "Use only a match ID to inspect event coverage.")
        start = perf_counter()
        data = heatmaps.options(dataset_id, arguments.get("match_id"))
        return envelope(start, name, "Event dataset coverage", data["data_source"], None, data["matches"],
                        data["sql_queries"], "Inspect the available source tables and recorded matches.",
                        summary=f"{len(data['matches'])} recorded matches. Supported layers: " + ", ".join(data["layers"]),
                        metrics={"matches": len(data["matches"]), "available_layers": list(data["layers"])})
    if name == "compare_heatmaps":
        params = {**arguments, "dataset_id": dataset_id}
        for side in ("first", "second"):
            if isinstance(params.get(side), dict):
                params[side] = scoped(dataset_id, params[side], clarification)
        req = heatmaps.Compare.model_validate(params)
        return heatmaps.execute(req, "compare")
    params = scoped(dataset_id, arguments, clarification)
    if name == "generate_player_heatmap" and not params.get("player_id"):
        choices = heatmaps.options(dataset_id, params["match_id"])["selections"]
        raise ToolClarification("Which recorded player should the heatmap show?",
                                [f"{row['player_name']} ({row['player_id']})" for row in choices if row["player_name"]][:12])
    if name in DEFAULTS:
        params.setdefault("layer", DEFAULTS[name])
    if "layer" not in params:
        layers = heatmaps.options(dataset_id, params["match_id"])["layers"]
        if "activity" not in layers and "shots" in layers:
            params["layer"] = "shots"
    req = heatmaps.Heatmap.model_validate({"dataset_id": dataset_id, **params})
    return heatmaps.execute(req, "zones" if name == "calculate_pitch_zone_statistics" else "generate")
