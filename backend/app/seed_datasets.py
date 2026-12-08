"""Restore the owner's CSV seed bundle from private service files."""
import base64
from hashlib import sha256
from io import BytesIO
import logging
from zipfile import ZipFile

import duckdb

from app import config
from app.database.connection import open_readonly
from app.database.ingestion import ingest
from app.database.queries import metadata
from app.database.specialized import ingest_players, ingest_shots, ingest_spatial_events

PARTS = tuple(f"pitchiq-five-seed-{index}.txt" for index in range(1, 4))
PART_LIMIT = 900_000
FILES = {
    "premier-league": ("Premier League 2023/24", "reference", ("Premier_league.csv", "Premier_League.csv", "Premier_League")),
    "europe-top-five": ("European Top 5 Leagues 2024/25", "fixtures",
                        ("Europe_top_leagues.csv", "PitchIQ_European_League_Matches_2024_25.csv")),
    "historical-players": ("Historical Player Statistics", "player_stats", ("Player_stats.csv", "Player_statscsv")),
    "world-cup-shots": ("World Cup Final Shot Map", "shots", ("Shot_map.csv",)),
    "world-cup-events": ("World Cup Final Tactical Events", "events", ("Heatmap.csv", "Heatmapcsv")),
}
TABLES = {"reference": "matches", "fixtures": "matches", "shots": "shots",
          "events": "events", "player_stats": "player_season_stats"}
log = logging.getLogger("pitchiq.datasets")


def existing(identity, digest, table):
    path = config.DATA / f"{identity}.duckdb"
    if not path.is_file():
        return False
    try:
        with open_readonly(path) as con:
            return (metadata(con).get("seed_sha256") == digest
                    and metadata(con).get("seed_schema") == 1
                    and con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0)
    except (duckdb.Error, OSError, ValueError):
        return False


def restore(folder, jobs, lock, stop):
    def update(name, status, **fields):
        with lock:
            jobs[name].update(status=status, **fields)

    try:
        parts = [folder / part for part in PARTS]
        if any(path.stat().st_size > PART_LIMIT for path in parts):
            raise ValueError("Oversized seed file")
        packed = base64.b64decode(b"".join(b"".join(path.read_bytes().split()) for path in parts), validate=True)
        archive = ZipFile(BytesIO(packed))
    except Exception as exc:
        log.warning("Could not open private dataset bundle (%s)", type(exc).__name__)
        for name in FILES:
            update(name, "unavailable", detail="Check all three private Render seed files.")
        return

    with archive:
        members = archive.infolist()
        expected = {alias.casefold(): key for key, (_, _, aliases) in FILES.items() for alias in aliases}
        entries = {}
        for entry in members:
            key = expected.get(entry.filename.casefold())
            if key is None or key in entries or entry.file_size > config.MAX_UPLOAD:
                for name in FILES:
                    update(name, "unavailable", detail="Seed archive must contain exactly five recognized CSVs.")
                return
            entries[key] = entry
        if entries.keys() != FILES.keys():
            for name in FILES:
                update(name, "unavailable", detail="Seed archive must contain exactly five recognized CSVs.")
            return
        for name, (display, kind, _) in FILES.items():
            if stop.is_set():
                return
            update(name, "importing")
            try:
                entry = entries[name]
                with archive.open(entry) as stream:
                    raw = stream.read(config.MAX_UPLOAD + 1)
                if len(raw) > config.MAX_UPLOAD:
                    raise ValueError("Oversized seed CSV")
                digest = sha256(raw).hexdigest()
                identity = "epl-2324" if kind == "reference" else sha256(("pitchiq-seed:" + name).encode()).hexdigest()[:32]
                if not existing(identity, digest, TABLES[kind]):
                    provenance = {"id": identity, "seed_sha256": digest, "seed_schema": 1}
                    filename = entry.filename if entry.filename.lower().endswith(".csv") else entry.filename + ".csv"
                    if kind == "events":
                        ingest_spatial_events(raw, filename, {}, provenance={**provenance, "display_name": display})
                    elif kind == "shots":
                        ingest_shots(raw, display, {}, provenance=provenance)
                    elif kind == "player_stats":
                        ingest_players(raw, display, kind, {}, provenance=provenance)
                    else:
                        ingest(raw, filename, default=kind == "reference", require_football=True,
                               provenance={**provenance, "name": display})
                update(name, "ready", id=identity)
            except Exception as exc:
                log.warning("Could not restore seed %s (%s)", name, type(exc).__name__)
                update(name, "unavailable", detail="CSV import failed validation.")
