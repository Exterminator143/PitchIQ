"""Import a verified Football-Data.co.uk league and season."""
import argparse
from pathlib import Path
import sys

from acquisition import cached, checksum

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import config
from app.database.ingestion import ingest, read_csv

LEAGUES = {"E0": "Premier League", "SP1": "La Liga", "D1": "Bundesliga", "I1": "Serie A", "F1": "Ligue 1"}

def import_history(code, start, refresh=False):
    season = f"{start}/{(start + 1) % 100:02}"
    directory = f"{start % 100:02}{(start + 1) % 100:02}"
    url = f"https://www.football-data.co.uk/mmz4281/{directory}/{code}.csv"
    target = ROOT / "data" / "raw" / "football-data" / directory / (code + ".csv")
    def validate(raw):
        frame = read_csv(raw)
        if "Div" not in frame or set(frame["Div"].dropna()) != {code}:
            raise ValueError("Unexpected league code in source CSV.")
        return raw
    default_file = ROOT / "data" / "raw" / "E0.csv"
    if url == config.SOURCE and default_file.is_file() and not refresh:
        raw = validate(default_file.read_bytes())
    else:
        raw = cached(url, target, config.MAX_UPLOAD, validate, refresh)
    from app.database.ingestion import normalize
    matches, _ = normalize(read_csv(raw))
    if set(matches.season) != {season}:
        raise ValueError("CSV match dates do not match the requested season.")
    from app.database.connection import open_readonly
    from app.database.queries import metadata
    for path in config.DATA.glob("*.duckdb"):
        with open_readonly(path) as con:
            info = metadata(con)
            if info.get("source_sha256") == checksum(raw) or info["id"] == "epl-2324" and url == config.SOURCE:
                return info
    return ingest(raw, code + ".csv", provenance={"source": url, "name": f"{LEAGUES[code]} {season}",
        "competition": LEAGUES[code], "provider": "Football-Data.co.uk", "source_sha256": checksum(raw),
        "terms": "https://www.football-data.co.uk/data.php"})

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("league", choices=LEAGUES)
    parser.add_argument("start_year", type=int, choices=range(1993, 2100), metavar="START_YEAR")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    try:
        print(import_history(args.league, args.start_year, args.refresh)["name"])
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Import failed: {exc}. The original league CSV can be placed in the matching data/raw/football-data season folder.\n")
