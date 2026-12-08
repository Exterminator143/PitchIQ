import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app import config
from app.database.connection import dataset_path, open_readonly
from app.database.queries import inspect_schema, records
from app.database.specialized import ingest_players, ingest_shots, ingest_spatial_events

router = APIRouter(prefix="/api/datasets")
FEATURES = {
    "team_matches": ["team_analytics", "discover", "opposition", "trends", "simulation", "prediction"],
    "player_stats": ["player_scout", "hidden_gems", "starting_xi"],
    "events": ["heatmaps"],
    "tracking": ["tracking_replay"],
}

@router.get("/{dataset_id}/capabilities")
def capabilities(dataset_id: str):
    path = dataset_path(dataset_id)
    with open_readonly(path) as con:
        info = inspect_schema(con, detailed=True)
        kind = info.get("dataset_type", "team_matches" if info["football"] else "generic")
        scope_table = {"player_stats": "player_season_stats", "events": "shots" if "shots" in info["tables"] else "events", "team_matches": "matches"}.get(kind)
        scope = {"competitions": [], "seasons": [], "date_range": []}
        if scope_table:
            scope["seasons"] = [row[0] for row in con.execute(
                f"SELECT DISTINCT season FROM {scope_table} ORDER BY season LIMIT 50").fetchall()]
            has_competition = any(row[0] == "competition" for row in con.execute(f"DESCRIBE {scope_table}").fetchall())
            if has_competition:
                scope["pairs"] = records(con, f"SELECT DISTINCT competition, season FROM {scope_table} ORDER BY competition, season LIMIT 250")
                scope["competitions"] = list(dict.fromkeys(row["competition"] for row in scope["pairs"]))
            if kind == "team_matches":
                scope["date_range"] = [str(value) for value in con.execute(
                    "SELECT MIN(match_date), MAX(match_date) FROM matches").fetchone()]
                if not has_competition and (dataset_id == "epl-2324" or info.get("competition")):
                    scope["competitions"] = [info.get("competition", "Premier League")]
        counts = {table: item["row_count"] for table, item in info["tables"].items()}
        if kind == "events" and scope_table and "event_matches" not in counts:
            counts["event_matches"] = con.execute(f"SELECT COUNT(DISTINCT match_id) FROM {scope_table}").fetchone()[0]
        if "tracking_frames" in counts:
            counts["tracking_frame_count"], counts["tracking_player_ids"] = con.execute(
                "SELECT COUNT(DISTINCT frame_id), COUNT(DISTINCT entity_id) FILTER (WHERE side <> 'Ball') FROM tracking_frames"
            ).fetchone()
    columns = {table: meta["columns"] for table, meta in info["tables"].items()}
    metrics = [key for key, value in info["metrics"].items() if value["available"]]
    if kind == "events":
        metrics = [column["name"] for column in columns[scope_table] if column["missing"] < info["tables"][scope_table]["row_count"]
                   and column["name"] in {"xg", "outcome", "x", "y"}]
    if kind == "player_stats":
        from app.database.specialized import NUMERIC
        metrics = [column["name"] for column in columns["player_season_stats"] if column["name"] in NUMERIC
                   and column["missing"] < info["tables"]["player_season_stats"]["row_count"]]
    return {**info, **scope, "dataset_id": dataset_id, "dataset_type": kind,
            "source_url": info.get("source_url") or (info["source"] if info["source"].startswith("https://") else None),
            "row_count": info["input_rows"], "table_counts": counts, "storage_bytes": path.stat().st_size,
            "visualizations": (["Shot maps"] if "shots" in counts else [])
                + (["Event heatmaps", "Passing networks"] if {"events", "passes"} <= counts.keys() else [])
                + (["Rolling trends", "Team radar"] if kind == "team_matches" else [])
                + (["Player radar", "Recruitment rankings", "Lineup maps"] if kind == "player_stats" else [])
                + (["Tracking frame replay"] if kind == "tracking" else []),
            "available_columns": columns,
            "supported_metrics": metrics, "supported_features": ["sql_analyst", "csv_export", *FEATURES.get(kind, []),
                                                               *(["shot_maps"] if "shots" in counts else [])],
            "missing_data_summary": {table: {column["name"]: column["missing"] for column in entries}
                                     for table, entries in columns.items()},
            "ingestion_timestamp": info.get("ingestion_timestamp") or
            datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()}

@router.post("/upload/football-data", status_code=201)
async def specialized_upload(
    kind: Literal["player_stats", "player_profiles", "market_values", "events", "spatial_events"] = Form(...),
    mapping: str = Form(default="{}", max_length=12000),
    file: UploadFile = File(...),
):
    filename = file.filename or ""
    if not filename.lower().endswith(".csv") or any(char in filename for char in "/\\:\0\r\n"):
        raise HTTPException(422, "Choose a UTF-8 CSV with a valid filename.")
    raw = await file.read(config.MAX_UPLOAD + 1)
    if len(raw) > config.MAX_UPLOAD:
        raise HTTPException(413, "CSV exceeds 10 MB.")
    try:
        header_mapping = json.loads(mapping)
        if kind == "spatial_events":
            dataset = await run_in_threadpool(ingest_spatial_events, raw, filename, header_mapping)
        elif kind == "events":
            dataset = await run_in_threadpool(ingest_shots, raw, filename, header_mapping)
        else:
            dataset = await run_in_threadpool(ingest_players, raw, filename, kind, header_mapping)
        return dataset
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
