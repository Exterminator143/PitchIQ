"""Import a bounded synchronized sample from Metrica Sports Sample Game 1."""
import argparse
import csv
import io
from pathlib import Path
from statistics import median
import sys

from acquisition import cached, checksum, fetch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import pandas as pd
from app import config
from app.database.specialized import persist_special

SOURCE = "https://github.com/metrica-sports/sample-data"
PREFIX = "https://raw.githubusercontent.com/metrica-sports/sample-data/master/data/Sample_Game_1/"

def download_side(side, count, folder):
    filename = f"Sample_Game_1_RawTrackingData_{side}_Team.csv"
    path = folder / f"{side.lower()}-{count}.csv"
    if not path.exists():
        def read_window(response):
            # Stop reading once the demo window is complete.
            lines = []
            for _ in range(count + 3):
                line = response.readline(8193)
                if not line or len(line) > 8192:
                    raise ValueError(f"Unexpected {side} tracking record length or sample size.")
                lines.append(line)
            return b"".join(lines)
        raw = fetch(PREFIX + filename, read_window)
        normalize(raw, side)
        folder.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(raw)
        temporary.replace(path)
    return cached(PREFIX + filename, path, 8 * 1024 * 1024, lambda content: content)

def normalize(raw, side):
    csv_rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    next(csv_rows)
    next(csv_rows)
    headers = next(csv_rows)
    if headers[:3] != ["Period", "Frame", "Time [s]"]:
        raise ValueError("Unexpected Metrica tracking headers.")
    points, clock = [], []
    for row in csv_rows:
        if len(row) != len(headers):
            raise ValueError("Invalid tracking row width.")
        period, frame, timestamp = int(row[0]), int(row[1]), float(row[2])
        if clock and frame <= clock[-1][0]:
            raise ValueError("Duplicate or unordered frames.")
        clock.append((frame, timestamp, period))
        for index in range(3, len(headers)-1, 2):
            label = headers[index]
            if label == "Ball" and side == "Away":
                continue
            pair = [None if item.strip().casefold() in {"", "nan"} else float(item) for item in row[index:index+2]]
            if any(item is not None and not -1 <= item <= 2 for item in pair):
                raise ValueError("Tracking coordinate outside the normalized source bounds.")
            x, y = pair
            points.append({"match_id": "Sample_Game_1", "frame_id": frame, "timestamp_seconds": timestamp, "period": period,
                           "entity_id": "ball" if label == "Ball" else side + ":" + label,
                           "side": "Ball" if label == "Ball" else side, "x_source": x, "y_source": y,
                           "outside_pitch": any(item is not None and not 0 <= item <= 1 for item in pair),
                           "x_metres": x * 105 if x is not None else None, "y_metres": y * 68 if y is not None else None})
    return points, clock

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, choices=range(2, 1001), metavar="2..1000", default=100)
    args = parser.parse_args()
    folder = config.RAW / "metrica"
    home_raw, away_raw = [download_side(side, args.frames, folder) for side in ("Home", "Away")]
    home, clock = normalize(home_raw, "Home")
    away, away_clock = normalize(away_raw, "Away")
    if clock != away_clock or len(clock) != args.frames:
        raise ValueError("Home and away frame timelines do not match.")
    frequency = 1 / median(b[1] - a[1] for a, b in zip(clock, clock[1:]))
    version = checksum(home_raw + away_raw)
    from app.database.connection import open_readonly
    from app.database.queries import metadata
    for path in config.DATA.glob("*.duckdb"):
        with open_readonly(path) as con:
            if metadata(con).get("import_version") == version:
                print("Metrica sample already imported.")
                return
    info = persist_special("tracking", "Metrica Sample Game 1", "Metrica Sports",
        {"tracking_frames": pd.DataFrame(home + away)}, source_url=SOURCE, terms=SOURCE + "#legal-stuff",
        import_version=version, pitch_length=105, pitch_width=68, sampling_hz=round(frequency, 4),
        coordinates="Source 0–1, top-left origin. Metres also stored.")
    print(f"Imported {len(clock)} frames at {frequency:.2f} Hz ({info['id']}).")

if __name__ == "__main__":
    main()
