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
from app.database.specialized import ingest_players, ingest_shots

PARTS = ("pitchiq-seed-1.txt", "pitchiq-seed-2.txt")
FILES = {
    "E0.csv": "reference",
    "D1.csv": "fixtures",
    "F1.csv": "fixtures",
    "I1.csv": "fixtures",
    "SP1.csv": "fixtures",
    "argentina-france-2022-shot-map.csv": "events",
    "PitchIQ_Understat_Player_Stats.csv": "player_stats",
    "PitchIQ_Premier_League_2024_25.csv": "player_stats",
}
TABLES = {"reference": "matches", "fixtures": "matches", "events": "shots",
          "player_stats": "player_season_stats"}
log = logging.getLogger("pitchiq.datasets")


def existing(identity, digest, table):
    path = config.DATA / f"{identity}.duckdb"
    if not path.is_file():
        return False
    try:
        with open_readonly(path) as con:
            return (metadata(con).get("seed_sha256") == digest
                    and con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0)
    except (duckdb.Error, OSError, ValueError):
        return False


def restore(folder, jobs, lock, stop):
    def update(name, status, **fields):
        with lock:
            jobs[name].update(status=status, **fields)

    try:
        parts = [folder / part for part in PARTS]
        if any(path.stat().st_size > 900_000 for path in parts):
            raise ValueError("Oversized seed file")
        packed = base64.b64decode(b"".join(b"".join(path.read_bytes().split()) for path in parts), validate=True)
        archive = ZipFile(BytesIO(packed))
    except Exception as exc:
        log.warning("Could not open private dataset bundle (%s)", type(exc).__name__)
        for name in FILES:
            update(name, "unavailable", detail="Check both private Render seed files.")
        return

    with archive:
        for name, kind in FILES.items():
            if stop.is_set():
                return
            update(name, "importing")
            try:
                entry = archive.getinfo(name)
                if entry.file_size > config.MAX_UPLOAD:
                    raise ValueError("Oversized seed CSV")
                with archive.open(entry) as stream:
                    raw = stream.read(config.MAX_UPLOAD + 1)
                if len(raw) > config.MAX_UPLOAD:
                    raise ValueError("Oversized seed CSV")
                digest = sha256(raw).hexdigest()
                identity = "epl-2324" if kind == "reference" else sha256(("pitchiq-seed:" + name).encode()).hexdigest()[:32]
                if not existing(identity, digest, TABLES[kind]):
                    provenance = {"id": identity, "seed_sha256": digest}
                    if kind == "events":
                        ingest_shots(raw, name, {}, provenance=provenance)
                    elif kind == "player_stats":
                        ingest_players(raw, name, kind, {}, provenance=provenance)
                    else:
                        info = ingest(raw, name, default=kind == "reference", provenance=provenance)
                        if not info["football"]:
                            raise ValueError("Unexpected fixture schema")
                update(name, "ready", id=identity)
            except Exception as exc:
                log.warning("Could not restore seed %s (%s)", name, type(exc).__name__)
                update(name, "unavailable", detail="CSV import failed validation.")
