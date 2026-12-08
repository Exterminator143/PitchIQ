"""Acquire a small window of real SkillCorner broadcast tracking."""
import argparse
import json
from pathlib import Path
import sys

from acquisition import cached, checksum, fetch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import pandas as pd
from app import config
from app.database.connection import open_readonly
from app.database.queries import metadata
from app.database.specialized import persist_special

SOURCE = "https://github.com/SkillCorner/opendata"

def acquire(match_id, limit):
    archive = config.RAW / "skillcorner" / str(match_id)
    base = f"SkillCorner/opendata/master/data/matches/{match_id}/{match_id}"
    detail = cached(f"https://raw.githubusercontent.com/{base}_match.json", archive / "match.json", 2_000_000, json.loads)
    path = archive / f"active-{limit}.jsonl"
    if not path.is_file():
        def read_window(stream):
            accepted = []
            for _ in range(4000):
                line = stream.readline(65537)
                if not line or len(line) > 65536:
                    break
                entry = json.loads(line)
                if entry.get("period") in (1, 2) and entry.get("timestamp") is not None and entry.get("player_data"):
                    accepted.append(line)
                    if len(accepted) == limit:
                        break
            if len(accepted) != limit:
                raise ValueError("A bounded active-frame window was unavailable.")
            return b"".join(accepted)
        raw = fetch(f"https://media.githubusercontent.com/media/{base}_tracking_extrapolated.jsonl", read_window)
        partial = path.with_suffix(".tmp")
        partial.write_bytes(raw)
        partial.replace(path)
    raw = cached(f"https://media.githubusercontent.com/media/{base}_tracking_extrapolated.jsonl", path, 4_000_000, lambda value: value)
    version = checksum(raw + str(match_id).encode())
    for file in config.DATA.glob("*.duckdb"):
        with open_readonly(file) as connection:
            if metadata(connection).get("import_version") == version:
                return f"Already imported {limit} frames"
    length, width = detail["pitch_length"], detail["pitch_width"]
    sides = {row["id"]: "Home" if row["team_id"] == detail["home_team"]["id"] else "Away" for row in detail["players"]}
    rows, frame_ids = [], set()
    for line in raw.splitlines():
        frame = json.loads(line)
        if frame["frame"] in frame_ids:
            raise ValueError("Duplicate tracking frame.")
        frame_ids.add(frame["frame"])
        players = frame["player_data"]
        if len({player["player_id"] for player in players}) != len(players):
            raise ValueError("Duplicate tracking identity in frame.")
        points = [(str(p["player_id"]), sides.get(p["player_id"], "Unknown"), p) for p in players]
        points.append(("ball", "Ball", frame["ball_data"] or {}))
        parts = frame["timestamp"].split(":")
        time = sum(float(part) * 60 ** index for index, part in enumerate(reversed(parts)))
        for identity, side, point in points:
            x, y = point.get("x"), point.get("y")
            if any(value is not None and not -250 < value < 250 for value in (x, y)):
                raise ValueError("Invalid tracking coordinate.")
            rows.append({"match_id": str(match_id), "frame_id": frame["frame"], "period": frame["period"],
                         "timestamp_seconds": time, "entity_id": identity, "side": side, "x_metres": x, "y_metres": y,
                         "x_source": x / length + .5 if x is not None else None,
                         "y_source": y / width + .5 if y is not None else None,
                         "is_detected": point.get("is_detected")})
    info = persist_special("tracking", f"SkillCorner match {match_id}", "SkillCorner",
        {"tracking_frames": pd.DataFrame(rows)}, source_url=SOURCE, terms=SOURCE, import_version=version,
        pitch_length=length, pitch_width=width, sampling_hz=10,
        coordinates="SkillCorner native centered metres stored in x_metres/y_metres; x_source/y_source are normalized for display.")
    return f"Imported {len(frame_ids)} frames ({info['id']})"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--match", type=int, required=True)
    parser.add_argument("--frames", type=int, choices=range(2, 201), metavar="2..200", default=100)
    args = parser.parse_args()
    print(acquire(args.match, args.frames))
