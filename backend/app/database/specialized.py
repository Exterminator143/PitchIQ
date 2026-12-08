from datetime import datetime, timezone
import re
from uuid import uuid4

import pandas as pd

from app.database.ingestion import persist_dataset, read_csv

PLAYER_FIELDS = {
    "player_id", "player_name", "team", "competition", "season", "nationality", "age", "position",
    "primary_position", "secondary_positions", "minutes", "appearances", "goals", "assists",
    "expected_goals", "expected_assists", "shots", "shots_on_target", "key_passes", "progressive_passes",
    "progressive_carries", "tackles", "interceptions", "clearances", "aerial_duels_won",
    "aerial_duels_attempted", "passing_accuracy", "dribbles_completed", "market_value", "currency",
    "valuation_date", "saves", "goals_conceded", "clean_sheets",
}
NUMERIC = PLAYER_FIELDS - {"player_id", "player_name", "team", "competition", "season", "nationality",
                           "position", "primary_position", "secondary_positions", "currency", "valuation_date"}
ALIASES = {"id": "player_id", "player": "player_name", "name": "player_name", "club": "team",
           "league": "competition", "pos": "position", "min": "minutes", "gls": "goals", "ast": "assists",
           "xg": "expected_goals", "xa": "expected_assists", "value": "market_value"}

def canonical_columns(headers, fields, aliases=None):
    normalized = {}
    for name in headers:
        key = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")
        key = (aliases or {}).get(key, key)
        if key in fields and key not in normalized:
            normalized[key] = name
    return normalized

def map_frame(raw, fields, required, mapping, aliases=None, string_columns=()):
    frame = read_csv(raw)
    selected = canonical_columns(frame.columns, fields, aliases)
    if not isinstance(mapping, dict) or any(k not in fields or not isinstance(v, str) or v not in frame for k, v in mapping.items()):
        raise ValueError("Map canonical fields to actual source headers.")
    selected.update(mapping)
    if missing := sorted(required - set(selected)):
        raise ValueError("Missing columns: " + ", ".join(missing))
    if len(set(selected.values())) != len(selected):
        raise ValueError("Each source column can be mapped only once.")
    if set(selected) & set(string_columns):
        import io
        text_frame = pd.read_csv(io.StringIO(raw.decode("utf-8-sig")), dtype="string",
                                 keep_default_na=False, na_values=[""])
        text_frame.columns = frame.columns
        for field in set(selected) & set(string_columns):
            frame[selected[field]] = text_frame[selected[field]]
    return frame[list(selected.values())].rename(columns={value: key for key, value in selected.items()})

def numeric_nullable(frame, fields, maxima=None):
    for key in frame.columns.intersection(fields):
        raw = frame[key].astype("string").str.strip().replace("", pd.NA)
        number = pd.to_numeric(raw, errors="coerce")
        ceiling = (maxima or {}).get(key, 1e12)
        if ((raw.notna() & number.isna()) | (number.notna() & ((number < 0) | (number > ceiling)))).any():
            raise ValueError(f"{key} contains an invalid number.")
        frame[key] = number.astype("Float64")

def persist_special(dataset_type, name, source, tables, raw=None, **extras):
    if not name or len(name) > 180:
        raise ValueError("Provide a filename of up to 180 characters.")
    info = {"id": uuid4().hex, "name": name, "football": False, "dataset_type": dataset_type, "source": source,
            "tables": list(tables), "input_rows": len(next(iter(tables.values()))),
            "ingestion_timestamp": datetime.now(timezone.utc).isoformat(), **extras}
    return persist_dataset(info, tables, raw=raw)

def ingest_players(raw, filename, kind, mapping, *, provenance=None):
    scope = {"player_id", "player_name"}
    if kind == "player_stats":
        scope.update(("competition", "season", "team", "minutes"))
    if kind == "market_values":
        scope.update(("market_value", "currency", "valuation_date"))
    frame = map_frame(raw, PLAYER_FIELDS, scope, mapping, ALIASES,
                      string_columns=PLAYER_FIELDS - NUMERIC)
    if kind == "player_stats" and not {"position", "primary_position"} & set(frame.columns):
        raise ValueError("Player statistics require position or primary_position.")
    for key in frame.columns.difference(NUMERIC):
        frame[key] = frame[key].astype("string").str.strip().replace("", pd.NA)
    critical = scope - {"minutes", "market_value"}
    if frame[list(critical)].isna().any().any():
        raise ValueError("Player identity and scope columns must be recorded on every row.")
    if "age" in frame:
        numeric_nullable(frame, NUMERIC, {"age": 100, "passing_accuracy": 100})
    else:
        numeric_nullable(frame, NUMERIC, {"passing_accuracy": 100})
    if kind == "player_stats":
        position = frame.get("primary_position", pd.Series(pd.NA, index=frame.index, dtype="string"))
        frame["position"] = position.fillna(frame.get("position", position))
        if frame["position"].isna().any():
            raise ValueError("Every player statistics row needs a position.")
    if "currency" in frame:
        frame["currency"] = frame["currency"].str.upper()
    if "valuation_date" in frame:
        if (frame["valuation_date"].notna() & pd.to_datetime(frame["valuation_date"], format="%Y-%m-%d", errors="coerce").isna()).any():
            raise ValueError("Valuation dates must be ISO calendar dates.")
    keys = ["player_id", "competition", "season", "team"] if kind == "player_stats" else (
        ["player_id", "valuation_date", "currency"] if kind == "market_values" else ["player_id"])
    if frame.duplicated(keys).any():
        raise ValueError("Duplicate player records in the same scope. Use stable player IDs and separate club stints.")
    table = {"player_stats": "player_season_stats", "player_profiles": "players", "market_values": "player_market_values"}[kind]
    return persist_special(kind, filename, filename, {table: frame}, raw=raw, **(provenance or {}))

SHOT_FIELDS = {"shot_id", "match_id", "player_id", "player_name", "team", "competition", "season",
               "period", "minute", "second", "x", "y", "end_x", "end_y", "xg",
               "outcome", "body_part", "shot_type", "play_pattern"}
SHOT_REQUIRED = {"shot_id", "match_id", "team", "competition", "season", "x", "y", "minute", "outcome"}
SHOT_NUMERIC = {"period", "minute", "second", "x", "y", "end_x", "end_y", "xg"}

def validate_shots(frame):
    if frame.empty or not SHOT_REQUIRED <= set(frame.columns):
        raise ValueError("No complete shot schema is available.")
    for key in frame.columns.difference(SHOT_NUMERIC):
        frame[key] = frame[key].astype("string").str.strip().replace("", pd.NA)
    numeric_nullable(frame, SHOT_NUMERIC, {"x": 120, "y": 80, "end_x": 120, "end_y": 80, "xg": 1,
                                          "minute": 180, "second": 59, "period": 5})
    if frame[list(SHOT_REQUIRED)].isna().any().any() or frame.duplicated(["match_id", "shot_id"]).any():
        raise ValueError("Shot identity, location and scope are required. Duplicate shots are invalid.")
    return frame

def ingest_shots(raw, filename, mapping, *, provenance=None):
    frame = map_frame(raw, SHOT_FIELDS, SHOT_REQUIRED, mapping, string_columns=SHOT_FIELDS - SHOT_NUMERIC)
    return persist_special("events", filename, filename, {"shots": validate_shots(frame)}, raw=raw,
                           coordinates="StatsBomb-compatible 120 × 80, attack toward x=120", **(provenance or {}))



SPATIAL_FIELDS = SHOT_FIELDS | {"event_id", "event_type", "team_id", "timestamp", "position",
                                "recipient_id", "recipient_name", "coordinate_system", "source"}
SPATIAL_REQUIRED = {"event_id", "event_type", "match_id", "team", "competition", "season", "minute", "x", "y"}
DEFENSIVE_TYPES = {"Block", "Clearance", "Duel", "Interception", "Pressure", "Ball Recovery"}


def ingest_spatial_events(raw, filename, mapping, *, provenance=None):
    """Load already oriented StatsBomb-style event observations from a CSV."""
    frame = map_frame(raw, SPATIAL_FIELDS, SPATIAL_REQUIRED, mapping, string_columns=SPATIAL_FIELDS - SHOT_NUMERIC)
    for key in frame.columns.difference(SHOT_NUMERIC):
        frame[key] = frame[key].astype("string").str.strip().replace("", pd.NA)
    numeric_nullable(frame, SHOT_NUMERIC, {"x": 120, "y": 80, "end_x": 120, "end_y": 80,
                                          "xg": 1, "minute": 180, "second": 59, "period": 5})
    if frame[list(SPATIAL_REQUIRED - {"x", "y"})].isna().any().any() or frame["event_id"].duplicated().any():
        raise ValueError("Event IDs must be unique and event identity, minute, and match scope are required.")
    if "coordinate_system" in frame and not frame["coordinate_system"].dropna().str.casefold().eq("statsbomb").all():
        raise ValueError("Heatmap CSVs require StatsBomb 120 x 80 coordinates oriented toward x=120.")
    if not (frame.x.notna() & frame.y.notna()).any():
        raise ValueError("The event CSV does not contain any complete pitch coordinates.")
    for key in ("player_id", "player_name", "period", "end_x", "end_y", "outcome", "recipient_id",
                "recipient_name", "xg", "body_part", "shot_type", "play_pattern"):
        if key not in frame:
            frame[key] = pd.Series(pd.NA, index=frame.index, dtype="Float64" if key in SHOT_NUMERIC else "string")
    tables = {"events": frame}
    for table, kinds in (("passes", {"Pass"}), ("carries", {"Carry"}), ("defensive_actions", DEFENSIVE_TYPES)):
        subset = frame[frame.event_type.isin(kinds)].copy()
        if not subset.empty:
            if table == "passes":
                subset.loc[subset.outcome.str.casefold().eq("complete").fillna(False), "outcome"] = pd.NA
            tables[table] = subset
    shots = frame[frame.event_type.eq("Shot") & frame.x.notna() & frame.y.notna() & frame.outcome.notna()].copy()
    if not shots.empty:
        shots["shot_id"] = shots["event_id"]
        tables["shots"] = shots[sorted(SHOT_FIELDS & set(shots))]
    declared = sorted(set(frame["source"].dropna())) if "source" in frame else []
    extras = {"source_url": "https://github.com/hudl/open-data"} if declared == ["StatsBomb Open Data"] else {}
    extras.update(provenance or {})
    name = extras.pop("display_name", filename)
    return persist_special("events", name, declared[0] if len(declared) == 1 else filename, tables, raw=raw,
                           coordinates="StatsBomb 120 x 80; attacking direction x=120 (CSV source convention).", **extras)
