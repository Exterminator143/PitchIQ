"""Acquire a bounded StatsBomb event subset without cloning the source repository."""

import argparse
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pandas as pd
from app.database.specialized import persist_special, validate_shots

SOURCE = "https://github.com/statsbomb/open-data"
RAW_BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data/"

def download(relative, archive):
    filename = archive / relative
    if filename.is_file():
        raw = filename.read_bytes()
    else:
        with urlopen(Request(RAW_BASE + relative, headers={"User-Agent": "PitchIQ open-data importer"}), timeout=25) as response:
            raw = response.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError(f"{relative} exceeds the allowed file size.")
    data = json.loads(raw)
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ValueError(f"Unexpected list format in {relative}.")
    if not filename.is_file():
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_bytes(raw)
    return data

def field(data, group, key):
    value = data.get(group)
    return value.get(key) if isinstance(value, dict) else None

def coords(data, n):
    return data[n] if isinstance(data, list) and len(data) > n else None

def import_subset(competition_id, season_id, match_ids=(), limit=2):
    archive = ROOT / "data" / "raw" / "statsbomb"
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
    fixtures, events, lineups, shots = [], [], [], []
    for match in subset:
        match_id = int(match["match_id"])
        fixtures.append({"match_id": str(match_id), "match_date": match["match_date"], "competition": name,
                         "season": season, "home_team": field(match, "home_team", "home_team_name"),
                         "away_team": field(match, "away_team", "away_team_name"), "home_goals": match.get("home_score"),
                         "away_goals": match.get("away_score")})
        for side in download(f"lineups/{match_id}.json", archive):
            for entry in side.get("lineup", []):
                lineups.append({"match_id": str(match_id), "team": side.get("team_name"),
                    "player_id": str(entry["player_id"]), "player_name": entry.get("player_name"),
                    "jersey_number": entry.get("jersey_number")})
        for event in download(f"events/{match_id}.json", archive):
            kind = field(event, "type", "name")
            location = event.get("location")
            source_id = field(event, "player", "id")
            row = {"match_id": str(match_id), "player_id": str(source_id) if source_id is not None else None,
                   "player_name": field(event, "player", "name"), "team": field(event, "team", "name"),
                   "competition": name, "season": season, "period": event.get("period"), "minute": event.get("minute"),
                   "second": event.get("second"), "x": coords(location, 0), "y": coords(location, 1),
                   "play_pattern": field(event, "play_pattern", "name")}
            events.append({**row, "event_id": event["id"], "event_type": kind})
            if kind == "Shot":
                detail = event["shot"]
                end = detail.get("end_location")
                shots.append({**row, "shot_id": event["id"], "end_x": coords(end, 0), "end_y": coords(end, 1),
                              "xg": detail.get("statsbomb_xg"), "outcome": (detail.get("outcome") or {}).get("name"), "body_part": (detail.get("body_part") or {}).get("name"),
                              "shot_type": (detail.get("type") or {}).get("name")})
    return persist_special("events", f"StatsBomb · {name} {season} ({len(subset)} matches)", "StatsBomb Open Data",
        {"shots": validate_shots(pd.DataFrame(shots)), "event_matches": pd.DataFrame(fixtures),
         "events": pd.DataFrame(events), "lineups": pd.DataFrame(lineups)}, source_url=SOURCE,
        coordinates="StatsBomb 120 × 80, attack toward x=120", subset_matches=len(subset),
        terms=SOURCE + "#terms--conditions")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--competition", type=int)
    parser.add_argument("--season", type=int)
    parser.add_argument("--match", type=int, action="append", default=[])
    parser.add_argument("--limit", type=int, default=2, choices=range(1, 11))
    args = parser.parse_args()
    try:
        if args.list:
            for entry in download("competitions.json", ROOT / "data" / "raw" / "statsbomb"):
                print(entry["competition_id"], entry["season_id"], entry["competition_name"], entry["season_name"])
            return
        if args.competition is None or args.season is None or len(args.match) > args.limit:
            parser.error("Provide competition and season and use --limit at least as large as your --match list.")
        dataset = import_subset(args.competition, args.season, args.match, args.limit)
        print(f"Imported {dataset['name']}: {dataset['input_rows']} shots (dataset {dataset['id']}).")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"StatsBomb import failed: {exc}\n")

if __name__ == "__main__":
    main()

