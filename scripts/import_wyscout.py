"""Normalize a local JSON event file from the public Wyscout Figshare release."""
import argparse
import json
from pathlib import Path
import sys

from acquisition import checksum
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import pandas as pd
from app.database.specialized import persist_special, validate_shots

SOURCE = "https://figshare.com/collections/Soccer_match_event_dataset/4415000"

def normalize(events, competition, season):
    rows, shots, seen = [], [], set()
    for event in events:
        identity = (str(event["matchId"]), str(event["id"]))
        if identity in seen:
            raise ValueError("Duplicate provider event ID for this match.")
        seen.add(identity)
        positions = event.get("positions") or []
        def point(index):
            if len(positions) <= index:
                return None, None
            xy = positions[index]["x"], positions[index]["y"]
            if any(not 0 <= value <= 100 for value in xy):
                raise ValueError("Wyscout coordinates must be in the source 0–100 range.")
            return xy
        x, y = point(0)
        ex, ey = point(1)
        tags = {tag["id"] for tag in event.get("tags", [])}
        elapsed = event["eventSec"]
        period = {"1H": (1, 0), "2H": (2, 45), "E1": (3, 90), "E2": (4, 105), "P": (5, 120)}.get(event["matchPeriod"])
        if period is None or not 0 <= elapsed <= 5400:
            raise ValueError("Invalid Wyscout period or event clock.")
        row = {"event_id": identity[1], "match_id": identity[0], "team": str(event["teamId"]),
               "player_id": str(event["playerId"]) if event.get("playerId") else None,
               "player_name": None, "competition": competition, "season": season, "period": period[0],
               "minute": period[1] + int(elapsed // 60), "second": int(elapsed % 60),
               "source_x": x, "source_y": y, "source_end_x": ex, "source_end_y": ey,
               "x": x * 1.2 if x is not None else None, "y": y * .8 if y is not None else None,
               "event_type": event["eventName"], "event_subtype": event.get("subEventName"),
               "tags_json": json.dumps(sorted(tags))}
        rows.append(row)
        if (row["event_type"] == "Shot" or row["event_subtype"] in {"Penalty", "Free kick shot"}) and x is not None and y is not None:
            shots.append({**row, "shot_id": identity[1], "outcome": "Goal" if 101 in tags else "Non-goal", "xg": None,
                          "end_x": ex * 1.2 if ex is not None else None, "end_y": ey * .8 if ey is not None else None})
    if not shots:
        raise ValueError("The selected file contains no mappable shots.")
    mapped = validate_shots(pd.DataFrame(shots))
    for key in ("source_x", "source_y", "source_end_x", "source_end_y"):
        mapped[key] = pd.to_numeric(mapped[key]).astype("Float64")
    return {"shots": mapped, "events": pd.DataFrame(rows)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--competition", required=True)
    parser.add_argument("--season", required=True)
    args = parser.parse_args()
    with args.file.open("rb") as source:
        raw = source.read(90_000_001)
    if len(raw) > 90_000_000:
        parser.error("Use a single competition file of at most 90 MB.")
    version = checksum(raw + f"\0{args.competition}\0{args.season}".encode())
    from app import config
    from app.database.connection import open_readonly
    from app.database.queries import metadata
    for path in config.DATA.glob("*.duckdb"):
        with open_readonly(path) as con:
            if metadata(con).get("import_version") == version:
                print("Wyscout file already imported.")
                return
    results = normalize(json.loads(raw), args.competition, args.season)
    info = persist_special("events", f"Wyscout {args.competition} {args.season}", "Wyscout via Figshare", results,
        provider="Wyscout", source_url=SOURCE, terms=SOURCE, import_version=version,
        coordinates="Wyscout 0–100 source; scaled to 120 × 80 for shot visualization.")
    print(f"Imported {len(results['events'])} events ({info['id']}).")

if __name__ == "__main__":
    main()
