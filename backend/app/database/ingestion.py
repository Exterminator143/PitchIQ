import csv
import io
import json
import os
import re
from uuid import uuid4

import duckdb
import pandas as pd

from app import config
from app.agent.metrics import AGGREGATES, RANKED

COMPETITIONS = {"E0": "Premier League", "D1": "Bundesliga", "F1": "Ligue 1",
                "I1": "Serie A", "SP1": "La Liga"}
CORE = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}
STATS = {
    "shots": ("HS", "AS"),
    "shots_on_target": ("HST", "AST"),
    "corners": ("HC", "AC"),
    "fouls": ("HF", "AF"),
    "yellow_cards": ("HY", "AY"),
    "red_cards": ("HR", "AR"),
}

def read_csv(raw):
    if not raw or len(raw) > config.MAX_UPLOAD:
        raise ValueError("CSV must be between 1 byte and 10 MB.")
    try:
        decoded = raw.decode("utf-8-sig")
        if "\x00" in decoded:
            raise ValueError("CSV contains binary data.")
        records = csv.reader(io.StringIO(decoded, newline=""), strict=True)
        headers = [header.strip() for header in next(records)]
        if not 1 <= len(headers) <= 128 or any(not h or len(h) > 100 or any(ord(c) < 32 for c in h) for h in headers):
            raise ValueError("Use 1–128 non-empty column names of up to 100 characters.")
        if len({h.casefold() for h in headers}) != len(headers):
            raise ValueError("Column names must be unique.")
        for row in records:
            if row and len(row) != len(headers):
                raise ValueError("CSV rows must have the same column count as the header.")
            if any(len(value) > 4000 for value in row):
                raise ValueError("CSV cells must be at most 4,000 characters.")
        frame = pd.read_csv(io.StringIO(decoded), keep_default_na=False, na_values=[""], low_memory=False)
        frame.columns = headers
        if frame.empty:
            raise ValueError("CSV contains no rows.")
        return frame
    except (UnicodeError, csv.Error, StopIteration, pd.errors.ParserError) as exc:
        raise ValueError("Upload a correctly formatted UTF-8 CSV.") from exc

def numeric(frame, key):
    if key not in frame:
        return pd.Series(pd.NA, index=frame.index, dtype="Int64")
    field = frame[key].astype("string").str.strip().replace("", pd.NA)
    values = pd.to_numeric(field, errors="coerce")
    if ((field.notna() & values.isna()) | (values.notna() & ((values < 0) | (values > 10000) | (values % 1 != 0)))).any():
        raise ValueError(f"{key} must contain non-negative whole numbers or blanks.")
    return values.astype("Int64")

def normalize(frame):
    hg, ag = numeric(frame, "FTHG"), numeric(frame, "FTAG")
    complete = hg.notna() & ag.notna()
    if not complete.any():
        raise ValueError("Football CSV contains no completed matches.")
    frame = frame.loc[complete]
    hg, ag = hg.loc[complete], ag.loc[complete]
    date_text = frame["Date"].astype("string").str.strip().str.replace("/", "-", regex=False)
    dates = pd.to_datetime(date_text, format="%Y-%m-%d", errors="coerce")
    for pattern in ("%d-%m-%Y", "%d-%m-%y"):
        unresolved = dates.isna()
        dates.loc[unresolved] = pd.to_datetime(date_text.loc[unresolved], format=pattern, errors="coerce")
    home = frame["HomeTeam"].astype("string").str.strip()
    away = frame["AwayTeam"].astype("string").str.strip()
    if (dates.isna() | home.fillna("").eq("") | away.fillna("").eq("") | home.eq(away).fillna(False)).any():
        raise ValueError("Completed matches need a valid date and two distinct teams.")
    start = dates.dt.year - (dates.dt.month < 7).astype(int)
    season = start.astype("Int64").astype("string") + "/" + (start + 1).astype("Int64").astype("string").str[-2:]
    division = frame["Div"].astype("string").str.strip().replace("", pd.NA) if "Div" in frame else pd.Series(pd.NA, index=frame.index, dtype="string")
    competition = division.replace(COMPETITIONS).fillna("Unspecified")
    columns = {"match_id": frame.index + 1, "match_date": dates.dt.date, "season": season,
               "division": division, "competition": competition}
    matches = pd.DataFrame({**columns, "home_team": home, "away_team": away, "home_goals": hg, "away_goals": ag,
                            "home_halftime_goals": numeric(frame, "HTHG"), "away_halftime_goals": numeric(frame, "HTAG")})
    for stat, (h, a) in STATS.items():
        matches[f"home_{stat}"] = numeric(frame, h)
        matches[f"away_{stat}"] = numeric(frame, a)
    if matches.duplicated(subset=["competition", "match_date", "home_team", "away_team"]).any():
        raise ValueError("CSV contains duplicate completed fixtures.")
    sides = []
    for venue, team, opponent in (("home", home, away), ("away", away, home)):
        scored, conceded = (hg, ag) if venue == "home" else (ag, hg)
        side = pd.DataFrame({**columns, "team": team, "opponent": opponent, "venue": venue,
                             "goals_for": scored, "goals_against": conceded})
        for stat in STATS:
            side[stat] = matches[f"{venue}_{stat}"]
        for key, flag in {"win": side.goals_for > side.goals_against, "draw": side.goals_for == side.goals_against,
                          "loss": side.goals_for < side.goals_against, "clean_sheet": side.goals_against.eq(0)}.items():
            side[key] = flag.astype("int8")
        side["points"] = 3 * side.win + side.draw
        side["result"] = side.win.map({1: "W", 0: "L"}).where(side.draw == 0, "D")
        sides.append(side)
    return matches, pd.concat(sides, ignore_index=True)

def ingest(raw, filename, default=False, provenance=None, *, require_football=False):
    if not filename or len(filename) > 180 or re.search(r'[\\/:\x00-\x1f]', filename) or not filename.lower().endswith(".csv"):
        raise ValueError("Choose a CSV file with a valid filename.")
    frame = read_csv(raw)
    football = CORE <= set(frame)
    if default and (not football or not {"FTR", "HTHG", "HTAG", *(c for pair in STATS.values() for c in pair)} <= set(frame)):
        raise ValueError("Premier League source headers do not match the expected format.")
    if require_football and not football:
        raise ValueError("Expected a Football-Data fixture CSV.")
    tables = {"records": frame}
    if football:
        matches, team_matches = normalize(frame)
        if default:
            # A double round-robin includes every ordered home/away pairing once.
            pairings = matches[["home_team", "away_team"]].drop_duplicates()
            if (len(matches) != 380 or len(pairings) != 380 or
                    team_matches.team.nunique() != 20 or set(matches.season) != {"2023/24"}):
                raise ValueError("Premier League source does not contain the complete 2023/24 season.")
        tables = {"matches": matches, "team_matches": team_matches}
    dataset_id = "epl-2324" if default else uuid4().hex
    metadata = {"id": dataset_id, "name": "Premier League 2023/24" if default else filename,
                "football": football, "source": config.SOURCE if default else filename,
                "input_rows": len(frame), "tables": [*tables, *(["team_season_stats"] if football else [])]}
    metadata.update(provenance or {})
    return persist_dataset(metadata, tables)

def persist_dataset(metadata, tables, raw=None):
    config.DATA.mkdir(parents=True, exist_ok=True)
    dst = config.DATA / f"{metadata['id']}.duckdb"
    tmp = config.DATA / f"{uuid4().hex}.tmp"
    archive = config.DATA / f"{metadata['id']}.source.csv"
    try:
        with duckdb.connect(str(tmp), config={"threads": "1", "memory_limit": "96MB"}) as connection:
            for name, data in tables.items():
                connection.register("incoming", data)
                connection.execute(f"CREATE TABLE {name} AS SELECT * FROM incoming")
                connection.unregister("incoming")
            if metadata["football"]:
                connection.execute(f"""CREATE VIEW team_season_stats AS
                    SELECT competition, season, team, {AGGREGATES} FROM ({RANKED}) GROUP BY competition, season, team""")
            connection.execute("CREATE TABLE dataset_metadata (payload VARCHAR)")
            connection.execute("INSERT INTO dataset_metadata VALUES (?)", [json.dumps(metadata)])
        if raw is not None:
            archive.write_bytes(raw)
        os.replace(tmp, dst)
    except Exception:
        if raw is not None:
            archive.unlink(missing_ok=True)
        raise
    finally:
        tmp.unlink(missing_ok=True)
    return metadata

def ingest_default(raw):
    return ingest(raw, "E0.csv", default=True)

