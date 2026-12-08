"""Scoped spatial analysis on the imported 120 x 80 event tables."""
from collections import defaultdict
from functools import lru_cache
from threading import Lock
from time import perf_counter
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.database.connection import dataset_path, open_readonly
from app.database.queries import metadata, records
from app.routes.intelligence import envelope

LAYERS = {
    "activity": ("events", "x", "y", "TRUE", "Activity"),
    "attack": ("events", "x", "y", "x >= 80", "Attacking-third activity"),
    "defence": ("defensive_actions", "x", "y", "TRUE", "Defensive actions"),
    "pass_origin": ("passes", "x", "y", "TRUE", "Pass origins"),
    "pass_destination": ("passes", "end_x", "end_y", "TRUE", "Pass destinations"),
    "shots": ("shots", "x", "y", "TRUE", "Shot density"),
    "xg": ("shots", "x", "y", "xg IS NOT NULL", "Recorded xG"),
    "carries": ("carries", "x", "y", "TRUE", "Carries"),
    "touches": ("events", "x", "y", "event_type = 'Touch'", "Recorded touches"),
    "average_positions": ("events", "x", "y", "player_id IS NOT NULL", "Average action positions"),
}
LIMIT = 25000
RENDER_LOCK = Lock()


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    match_id: str = Field(min_length=1, max_length=100)
    competition: str | None = Field(default=None, max_length=160)
    season: str | None = Field(default=None, max_length=80)
    team: str | None = Field(default=None, max_length=160)
    player_id: str | None = Field(default=None, max_length=100)
    layer: Literal["activity", "attack", "defence", "pass_origin", "pass_destination", "shots", "xg",
                   "carries", "touches", "average_positions"] = "activity"
    event_type: str | None = Field(default=None, max_length=90)
    start_minute: int = Field(default=0, ge=0, le=180)
    end_minute: int = Field(default=180, ge=0, le=180)
    half: Literal["all", "first", "second", "extra"] = "all"
    include_shootouts: bool = False
    render_mode: Literal["smooth", "contours", "grid"] = "smooth"
    palette: Literal["inferno", "turbo"] = "inferno"
    orientation: Literal["horizontal", "vertical"] = "horizontal"
    opacity: float = Field(default=0.95, ge=0.1, le=1, allow_inf_nan=False)
    bin_size: Literal[5, 10, 20] = 10
    smoothing: float = Field(default=4, ge=0, le=12, allow_inf_nan=False)
    normalization: Literal["count", "density", "percent", "per90"] = "count"

    @model_validator(mode="after")
    def check_range(self):
        if self.end_minute < self.start_minute:
            raise ValueError("End minute must be at or after start minute.")
        return self


class Heatmap(Settings):
    dataset_id: str = Field(max_length=40)


class Compare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str = Field(max_length=40)
    first: Settings
    second: Settings

    @model_validator(mode="after")
    def common_scale(self):
        keys = ("layer", "bin_size", "smoothing", "normalization", "render_mode", "palette", "orientation", "opacity", "include_shootouts")
        if any(getattr(self.first, key) != getattr(self.second, key) for key in keys):
            raise ValueError("Both maps must share density, display and shootout settings.")
        if self.first.layer == "average_positions":
            raise ValueError("Choose a density layer to compare distributions.")
        return self


def available(info):
    return {key: layer[-1] for key, layer in LAYERS.items() if layer[0] in info["tables"]}


def options(dataset_id, match_id=None):
    from app.agent.visualizations import catalog
    evidence = []
    with open_readonly(dataset_path(dataset_id)) as con:
        info = metadata(con)
        layers = available(info)
        if not layers:
            raise HTTPException(422, "Select a spatial event dataset such as StatsBomb.")

        def query(sql, params=()):
            evidence.append({"sql": sql, "parameters": list(params)})
            return records(con, sql, list(params))

        sql, matches = catalog(con, info)
        evidence.append({"sql": sql, "parameters": []})
        match = next((row for row in matches if str(row["match_id"]) == match_id), None)
        table = "events" if "events" in info["tables"] else "shots"
        columns = {row["column_name"] for row in query(f"DESCRIBE {table}")}
        if table == "shots" and "xg" not in columns:
            layers.pop("xg", None)
        player_fields = ", ".join(name if name in columns else f"NULL::VARCHAR AS {name}"
                                  for name in ("player_id", "player_name"))
        choices, event_types = [], []
        periods = []
        if match:
            if "period" in columns:
                periods = [r["period"] for r in query(f"SELECT DISTINCT period FROM {table} WHERE match_id=? AND period BETWEEN 1 AND 5", [match_id])]
            choices = query(f"""SELECT DISTINCT team, {player_fields} FROM {table}
                  WHERE match_id=? AND team IS NOT NULL ORDER BY team, player_name, player_id LIMIT 250""", [match_id])
            if table == "events":
                event_types = [r["event_type"] for r in query("""SELECT DISTINCT event_type FROM events
                    WHERE match_id=? AND event_type IS NOT NULL ORDER BY event_type LIMIT 80""", [match_id])]
            if "xg" in layers and not query("""SELECT count(*) AS n FROM shots WHERE match_id=? AND xg BETWEEN 0 AND 1
                 AND x BETWEEN 0 AND 120 AND y BETWEEN 0 AND 80""", [match_id])[0]["n"]:
                layers.pop("xg")
        if "Touch" not in event_types:
            layers.pop("touches", None)
    return {"data_source": info, "matches": matches, "match": match, "selections": choices,
            "event_types": event_types, "layers": layers, "sql_queries": evidence, "halves": any(p in (1, 2) for p in periods), "periods": sorted(periods), "columns": sorted(columns),
            "per90": bool(info.get("verified_playing_minutes") and "player_match_stats" in info["tables"])}


def sample(req):
    scope = options(req.dataset_id, req.match_id)
    match = scope["match"]
    if not match or any(value and match.get(key) != value for key, value in
                        (("competition", req.competition), ("season", req.season))):
        raise HTTPException(422, "Choose a recorded match in the selected competition and season.")
    if req.layer not in scope["layers"]:
        raise HTTPException(422, "This layer has no supported source coverage in the selected match.")
    choices = [r for r in scope["selections"] if (not req.team or r["team"].casefold() == req.team.casefold())
               and (not req.player_id or str(r["player_id"]) == req.player_id)]
    if (req.team or req.player_id) and not choices:
        raise HTTPException(422, "The selected player or team is unavailable in this match.")
    table, x, y, condition, _ = LAYERS[req.layer]
    if table == "shots" and req.event_type not in (None, "Shot"):
        raise HTTPException(422, "Shot layers support only Shot events.")
    columns = set(scope["columns"]) if table == "shots" else {"period", "player_id", "player_name"}
    if req.half != "all" and not scope["periods"]:
        raise HTTPException(422, "Recorded halves are unavailable in this dataset.")
    identifier = "player_id" if "player_id" in columns else "NULL::VARCHAR"
    name = "player_name" if "player_name" in columns else "NULL::VARCHAR"
    period = "period" if "period" in columns else "NULL::INTEGER"
    type_filter = " AND event_type=?" if req.event_type and table != "shots" else ""
    weight = "xg" if req.layer == "xg" else "1.0"
    periods = {"first": [1], "second": [2], "extra": [3, 4]}.get(req.half, [])
    params = [req.match_id, req.team, req.team, req.player_id, req.player_id, req.start_minute, req.end_minute,
              req.include_shootouts, not periods, periods]
    if type_filter:
        params.append(req.event_type)
    sql = f"""SELECT {x} AS x, {y} AS y, {weight} AS weight, {identifier} AS player_id, {name} AS player_name
        FROM {table} WHERE match_id=? AND (? IS NULL OR lower(team)=lower(?))
        AND (? IS NULL OR {identifier}=?) AND minute BETWEEN ? AND ?
        AND (? OR {period} IS NULL OR {period} < 5)
        AND (? OR {period} IN (SELECT UNNEST(?::INTEGER[])))
        AND {x} BETWEEN 0 AND 120 AND {y} BETWEEN 0 AND 80
        AND {weight} BETWEEN 0 AND 1 AND ({condition}){type_filter} LIMIT {LIMIT + 1}"""
    evidence = [*scope["sql_queries"], {"sql": sql, "parameters": params}]
    minutes = None
    with open_readonly(dataset_path(req.dataset_id)) as con:
        points = records(con, sql, params)
        if req.normalization == "per90":
            if not scope["per90"] or not req.player_id or req.include_shootouts or (req.half, req.start_minute, req.end_minute) != ("all", 0, 180):
                raise HTTPException(422, "Per 90 requires verified playing minutes for one player's full match.")
            minute_sql = "SELECT minutes FROM player_match_stats WHERE match_id=? AND player_id=? AND minutes>0 LIMIT 2"
            minute_params = [req.match_id, req.player_id]
            rows = records(con, minute_sql, minute_params)
            if len(rows) != 1:
                raise HTTPException(422, "Verified playing minutes are unavailable for this player and match.")
            minutes = rows[0]["minutes"]
            evidence.append({"sql": minute_sql, "parameters": minute_params})
    if len(points) > LIMIT:
        raise HTTPException(422, "Too many events. Narrow the time range or choose a player or team.")
    player = next((r["player_name"] for r in choices if req.player_id and r["player_name"]), None)
    qualifier = player or req.team or "Both teams"
    recorded_teams = sorted({r["team"] for r in scope["selections"]})
    match_name = match.get("title")
    match_name = match_name or (" vs ".join(recorded_teams) if len(recorded_teams) == 2 else "Recorded match")
    subject_teams = sorted({r["team"] for r in choices})
    if len(subject_teams) == 1:
        match = {**match, "subject_team": subject_teams[0],
                 "opponent": next((team for team in recorded_teams if team != subject_teams[0]), None)}
    return scope["data_source"], match, match_name, qualifier, points, evidence, minutes




def zones(points):
    totals = defaultdict(lambda: [0, 0.0])
    total = sum(row["weight"] for row in points)
    for row in points:
        x, y = row["x"], row["y"]
        third = "Defensive" if x < 40 else "Middle" if x < 80 else "Attacking"
        side = "Left" if y < 80 / 3 else "Central" if y < 160 / 3 else "Right"
        labels = [third + " third", side + " channel", third + " / " + side]
        if 18 <= y <= 62 and (x <= 18 or x >= 102):
            labels.append("Attacking penalty area" if x >= 102 else "Defensive penalty area")
        for zone in labels:
            totals[zone][0] += 1
            totals[zone][1] += row["weight"]
    order = ["Defensive third", "Middle third", "Attacking third", "Left channel", "Central channel", "Right channel",
             "Defensive penalty area", "Attacking penalty area"]
    order += [f"{third} / {side}" for third in ("Defensive", "Middle", "Attacking") for side in ("Left", "Central", "Right")]
    return [{"zone": name, "events": totals[name][0], "weight": round(totals[name][1], 6),
             "percent": round(100 * totals[name][0] / len(points), 2) if points else None,
             "weight_percent": round(100 * totals[name][1] / total, 2) if total else None} for name in order]


def grid(points, req, minutes):
    import numpy as np
    from scipy.ndimage import gaussian_filter
    size = req.bin_size if req.render_mode == "grid" else 1
    counts = np.zeros((80 // size, 120 // size))
    for point in points:
        row = min(int(point["y"] // size), counts.shape[0] - 1)
        column = min(int(point["x"] // size), counts.shape[1] - 1)
        counts[row, column] += point["weight"]
    if req.smoothing and req.render_mode != "grid":
        counts = gaussian_filter(counts, req.smoothing, mode="reflect")
    total = counts.sum()
    if req.normalization in {"density", "percent"} and total > 0:
        counts *= (100 if req.normalization == "percent" else 1 / size**2) / total
    elif req.normalization == "per90":
        counts *= 90 / minutes
    return counts


def artifact(req, data, matrix=None, scale=None, difference=False):
    from app.heatmap_render import render
    info, match, match_name, qualifier, points, _, minutes = data
    size = req.bin_size
    kind = "density"
    if req.layer == "average_positions":
        grouped = defaultdict(list)
        for p in points:
            grouped[p["player_id"]].append(p)
        rows = [{"player_name": g[0]["player_name"], "x": sum(p["x"] for p in g) / len(g),
                 "y": sum(p["y"] for p in g) / len(g), "actions": len(g)} for g in grouped.values()]
        kind = "points"
    else:
        matrix = grid(points, req, minutes) if matrix is None else matrix
        scale = float(abs(matrix).max()) if scale is None else scale
        cells = matrix
        if req.render_mode != "grid":
            cells = matrix.reshape(80 // size, size, 120 // size, size).sum(axis=(1, 3))
            if req.normalization == "density":
                cells = cells / size**2
        rows = [{"x": x * size, "y": y * size, "value": round(float(value), 8)}
                for y, values in enumerate(cells) for x, value in enumerate(values)]
    units = {"count": "Recorded xG" if req.layer == "xg" else "Events", "percent": "% of recorded weight",
             "density": "Share per square pitch unit", "per90": "Recorded weight per 90"}[req.normalization]
    title = "Difference (A minus B)" if difference else f"{LAYERS[req.layer][-1]} · {qualifier}"
    if req.half != "all" and not difference:
        title += " · " + ("Extra time" if req.half == "extra" else f"{req.half.title()} half")
    method = "Uses original StatsBomb coordinates on a 120 x 80 pitch. Each team attacks toward x=120."
    if kind == "points":
        method += " Points show each player's mean recorded action origin."
    elif req.render_mode == "grid":
        method += f" Grid uses {size}-unit bins without smoothing."
    else:
        method += f" Displays a 120 x 80 density grid with Gaussian sigma {req.smoothing:g} pitch units."
    method += " Zone counts use original events. Penalty shootouts are " + ("included when in scope." if req.include_shootouts else "excluded.")
    cell_size = size if req.render_mode == "grid" else 1
    legend_units = units if req.normalization == "density" else f"{units} per {cell_size} x {cell_size} pitch cell"
    name = "generate_player_heatmap" if req.player_id else "generate_team_heatmap"
    item = {"kind": kind, "title": title, "rows": rows if points or difference else [], "method": method,
            "source": info["source"], "source_url": info.get("source_url"), "match": match_name, "scope": match,
            "chart": None, "bin_size": size, "scale": scale, "units": units, "difference": difference,
            "event_count": None if difference else len(points), "zones": [] if difference else zones(points),
            "legend_units": legend_units, "orientation": req.orientation, "render_mode": req.render_mode,
            "palette": req.palette, "opacity": req.opacity,
            "context": {"name": name, "arguments": req.model_dump(exclude={"dataset_id"})}}
    if points or difference:
        item.update(render(item, matrix, RENDER_LOCK))
    return item


@lru_cache(maxsize=6)
def compute(dataset_id, version, payload, mode):
    start = perf_counter()
    limitation = "Event data represents discrete actions and cannot measure continuous movement or pitch control."
    if mode == "compare":
        req = Compare.model_validate_json(payload)
        a, b = (Heatmap(dataset_id=dataset_id, **part.model_dump()) for part in (req.first, req.second))
        da, db = sample(a), sample(b)
        ma, mb = grid(da[4], a, da[6]), grid(db[4], b, db[6])
        scale = float(max(abs(ma).max(), abs(mb).max()))
        items = [artifact(a, da, ma, scale), artifact(b, db, mb, scale)]
        delta = ma - mb
        if da[4] and db[4]:
            items.append(artifact(a, da, delta, float(abs(delta).max()), difference=True))
        for item in items:
            item["context"] = {"name": "compare_heatmaps", "arguments": req.model_dump(exclude={"dataset_id"})}
        rows = [{"zone": x["zone"], "events_a": x["events"], "events_b": y["events"],
                 "percentage_point_difference": round(x["percent"] - y["percent"], 2)
                 if x["percent"] is not None and y["percent"] is not None else None}
                for x, y in zip(items[0]["zones"], items[1]["zones"])]
        summary = f"A recorded {len(da[4])} events and B recorded {len(db[4])} events."
        if da[4] and db[4]:
            gap = max(rows[8:], key=lambda row: abs(row["percentage_point_difference"]))
            difference = gap["percentage_point_difference"]
            if difference:
                higher = da[3] if difference > 0 else db[3]
                summary += (f" The largest zone difference was {gap['zone']}, where {higher} had "
                            f"a {abs(difference):g} percentage-point higher share of recorded activity.")
        return envelope(start, mode, "Heatmap comparison", da[0], None, rows, da[5] + db[5],
                        "A and B share a scale and orientation. The difference scale is centered at zero.",
                        summary=summary,
                        filters=req.model_dump(), metrics={"event_count_a": len(da[4]), "event_count_b": len(db[4])},
                        visualizations=items, limitations=[limitation])
    req = Heatmap.model_validate_json(payload)
    data = sample(req)
    rows = zones(data[4])
    items = [] if mode == "zones" else [artifact(req, data)]
    method = items[0]["method"] if items else "Count validated event coordinates by thirds, channels and penalty areas."
    summary = f"{len(data[4])} recorded events for {data[3]}." if data[4] else "No recorded events match these filters."
    if data[4]:
        top = max(rows[8:], key=lambda row: row["events"])
        summary += f" Most active grid zone: {top['zone']} ({top['events']} events)."
    return envelope(start, "heatmap", LAYERS[req.layer][-1], data[0], data[1].get("season"), rows, data[5], method,
                    filters=req.model_dump(), scope=data[1], summary=summary, visualizations=items,
                    metrics={"event_count": len(data[4]), "total_recorded_xg": round(sum(r["weight"] for r in data[4]), 6)
                             if req.layer == "xg" and data[4] else None},
                    limitations=[limitation, "Zones are calculated from unsmoothed observations."])


def execute(req, mode="generate"):
    path = dataset_path(req.dataset_id)
    stat = path.stat()
    return compute(req.dataset_id, (str(path), stat.st_mtime_ns, stat.st_size), req.model_dump_json(), mode)
