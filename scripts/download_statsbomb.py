"""Acquire a bounded StatsBomb event subset without cloning the source repository."""

import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from acquisition import cached, checksum

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd
from app import config
from app.database.specialized import persist_special, validate_shots

SOURCE = "https://github.com/statsbomb/open-data"
RAW_BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data/"

def download(relative, archive):
    def validate(raw):
        value = json.loads(raw)
        if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
            raise ValueError(f"Unexpected list format in {relative}.")
        return value
    return cached(RAW_BASE + relative, archive / relative, 20 * 1024 * 1024, validate)

def field(data, group, key):
    value = data.get(group)
    return value.get(key) if isinstance(value, dict) else None

def coords(data, n):
    return data[n] if isinstance(data, list) and len(data) > n else None

def import_subset(competition_id, season_id, match_ids=(), limit=5, include_freeze_frames=True):
    archive = config.RAW / "statsbomb"
    competition = next((row for row in download("competitions.json", archive)
        if (row.get("competition_id"), row.get("season_id")) == (competition_id, season_id)), None)
    if not competition:
        raise ValueError("Select a competition and season from --list.")
    matches = download(f"matches/{competition_id}/{season_id}.json", archive)
    if match_ids:
        matches = [row for row in matches if row.get("match_id") in match_ids]
        if len(matches) != len(set(match_ids)):
            raise ValueError("One or more match IDs do not belong to the selected competition and season.")
    subset = matches[:limit]
    if not subset:
        raise ValueError("The selected season has no available matches.")
    name, season = competition["competition_name"], competition["season_name"]
    fixtures, events, lineups, shots, frames = [], [], [], [], []
    source_ids = sorted(str(match["match_id"]) for match in subset)
    version_tag = ":events-v2" if include_freeze_frames else ":events-v2:without-360"
    version = checksum((":".join(source_ids) + version_tag).encode())
    from app.database.connection import open_readonly
    from app.database.queries import metadata
    for path in config.DATA.glob("*.duckdb"):
        with open_readonly(path) as con:
            info = metadata(con)
            if info.get("import_version") == version:
                return info
    for match in subset:
        match_id = int(match["match_id"])
        fixtures.append({"match_id": str(match_id), "match_date": match["match_date"], "competition": name,
                         "season": season, "competition_id": competition_id, "season_id": season_id,
                         "home_team_id": field(match, "home_team", "home_team_id"),
                         "away_team_id": field(match, "away_team", "away_team_id"), "home_team": field(match, "home_team", "home_team_name"),
                         "away_team": field(match, "away_team", "away_team_name"), "home_goals": match.get("home_score"),
                         "away_goals": match.get("away_score")})
        for side in download(f"lineups/{match_id}.json", archive):
            for entry in side.get("lineup", []):
                lineups.append({"match_id": str(match_id), "team": side.get("team_name"),
                    "player_id": str(entry["player_id"]), "player_name": entry.get("player_name"),
                    "team_id": str(side["team_id"]), "jersey_number": entry.get("jersey_number"),
                    "nationality": field(entry, "country", "name"),
                    "positions_json": json.dumps(entry.get("positions", [])),
                    "appeared": bool(entry.get("positions"))})
        freeze_frames = []
        if include_freeze_frames:
            try:
                freeze_frames = download(f"three-sixty/{match_id}.json", archive)
            except HTTPError as exc:
                if exc.code != 404:
                    raise
        for frame in freeze_frames:
            for i, player in enumerate(frame.get("freeze_frame", [])):
                frames.append({"match_id": str(match_id), "event_id": frame["event_uuid"], "point_index": i,
                    "x": coords(player.get("location"), 0), "y": coords(player.get("location"), 1),
                    "teammate": player.get("teammate"), "actor": player.get("actor"),
                    "keeper": player.get("keeper"), "visible_area_json": json.dumps(frame.get("visible_area"))})
        for event in download(f"events/{match_id}.json", archive):
            kind = field(event, "type", "name")
            location = event.get("location")
            source_id = field(event, "player", "id")
            row = {"match_id": str(match_id), "player_id": str(source_id) if source_id is not None else None,
                   "player_name": field(event, "player", "name"), "team": field(event, "team", "name"),
                   "competition": name, "season": season, "period": event.get("period"), "minute": event.get("minute"),
                   "second": event.get("second"), "x": coords(location, 0), "y": coords(location, 1),
                   "play_pattern": field(event, "play_pattern", "name")}
            event_team_id = field(event, "team", "id")
            row.update(team_id=str(event_team_id) if event_team_id is not None else None, timestamp=event.get("timestamp"),
                       possession=event.get("possession"), duration=event.get("duration"))
            detail_key = {"Pass": "pass", "Carry": "carry", "Shot": "shot", "Duel": "duel",
                          "Dribble": "dribble", "Interception": "interception", "Block": "block",
                          "Clearance": "clearance", "Goal Keeper": "goalkeeper", "Substitution": "substitution"}.get(kind, "")
            details = event.get(detail_key) or {}
            end_location = details.get("end_location")
            events.append({**row, "event_id": event["id"], "event_type": kind, "event_index": event.get("index"),
                           "end_x": coords(end_location, 0), "end_y": coords(end_location, 1),
                           "recipient_id": field(details, "recipient", "id"), "recipient_name": field(details, "recipient", "name"),
                           "replacement_id": field(details, "replacement", "id"), "outcome": field(details, "outcome", "name"),
                           "shot_assist_id": details.get("assisted_shot_id"), "goal_assist": details.get("goal_assist"),
                           "formation": field(event, "tactics", "formation"),
                           "detail_json": json.dumps(details, ensure_ascii=False) if details else None})
            if kind == "Shot":
                detail = event["shot"]
                end = detail.get("end_location")
                shots.append({**row, "shot_id": event["id"], "end_x": coords(end, 0), "end_y": coords(end, 1),
                              "xg": detail.get("statsbomb_xg"), "outcome": (detail.get("outcome") or {}).get("name"), "body_part": (detail.get("body_part") or {}).get("name"),
                              "shot_type": (detail.get("type") or {}).get("name")})
    from statsbomb_tables import related_tables
    tables = {"shots": validate_shots(pd.DataFrame(shots)), "event_matches": pd.DataFrame(fixtures),
              "events": pd.DataFrame(events), "lineups": pd.DataFrame(lineups)}
    tables.update(related_tables(tables, frames))
    return persist_special("events", f"StatsBomb · {name} {season} ({len(subset)} matches)", "StatsBomb Open Data",
        tables, source_url=SOURCE, import_version=version, match_ids=source_ids, provider="StatsBomb",
        coordinates="StatsBomb 120 × 80, attack toward x=120", subset_matches=len(subset),
        terms=SOURCE + "#terms--conditions")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--provider-catalog", action="store_true", help="Inspect the public catalog via statsbombpy.")
    parser.add_argument("--competition", type=int)
    parser.add_argument("--season", type=int)
    parser.add_argument("--match", type=int, action="append", default=[])
    parser.add_argument("--limit", type=int, default=5, choices=range(1, 11))
    parser.add_argument("--without-360", action="store_true", help="Skip optional freeze frames.")
    args = parser.parse_args()
    try:
        if args.provider_catalog:
            from statsbombpy import sb
            columns = ["competition_id", "season_id", "competition_name", "season_name"]
            print(sb.competitions().loc[:, columns].to_string(index=False))
            return
        if args.list:
            for entry in download("competitions.json", config.RAW / "statsbomb"):
                print(entry["competition_id"], entry["season_id"], entry["competition_name"], entry["season_name"])
            return
        if args.competition is None or args.season is None or len(args.match) > args.limit:
            parser.error("Provide competition and season and use --limit at least as large as your --match list.")
        dataset = import_subset(args.competition, args.season, args.match, args.limit, not args.without_360)
        print(f"Imported {dataset['name']}: {dataset['input_rows']} shots (dataset {dataset['id']}).")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"StatsBomb import failed: {exc}\n")

if __name__ == "__main__":
    main()
