"""Restore the hosted demo catalog through the existing provider import scripts."""
from dataclasses import dataclass
import logging
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread

import duckdb

from app import config
from app import seed_datasets
from app.database.connection import open_readonly
from app.database.queries import metadata

log = logging.getLogger("pitchiq.datasets")


@dataclass(frozen=True)
class Dataset:
    key: str
    name: str
    command: tuple[str, ...]
    match_ids: tuple[str, ...] = ()
    provider: str = ""


def statsbomb(name, competition, season, *matches):
    scope = tuple(str(match) for match in matches)
    args = ("download_statsbomb.py", "--competition", str(competition), "--season", str(season), "--limit", str(len(matches)), "--without-360")
    return Dataset(f"statsbomb-{competition}-{season}", f"StatsBomb · {name}",
                   args + tuple(part for match in scope for part in ("--match", match)), scope)


CATALOG = (
    Dataset("epl-2324", "Premier League 2023/24", ("download_data.py",)),
    statsbomb("FIFA World Cup 2022", 43, 106, 3857271, 3857274, 3857276, 3857296, 3869685),
    Dataset("metrica", "Metrica Sample Game 1", ("download_metrica.py", "--frames", "100"),
            ("Sample_Game_1",), "Metrica Sports"),
    Dataset("skillcorner", "SkillCorner match 2017461", ("download_skillcorner.py", "--match", "2017461", "--frames", "100"),
            ("2017461",), "SkillCorner"),
    statsbomb("FIFA World Cup 2018", 43, 3, 8650),
    statsbomb("UEFA Euro 2024", 55, 282, 3930166),
    statsbomb("La Liga 2020/2021", 11, 90, 3773386),
    statsbomb("Champions League 2018/2019", 16, 4, 22912),
)


def matches_default(path, dataset):
    try:
        with open_readonly(path) as con:
            info = metadata(con)
            if info.get("id") != path.stem:
                return False
            if dataset.key == "epl-2324":
                return (path.stem == dataset.key and info.get("source") == config.SOURCE
                        and con.execute("""SELECT count(*), count(DISTINCT (home_team, away_team)),
                           count(DISTINCT home_team), min(season), max(season) FROM matches""").fetchone()
                        == (380, 380, 20, "2023/24", "2023/24")
                        and con.execute("SELECT count(*) FROM team_matches").fetchone() == (760,)
                        and con.execute("SELECT count(*) FROM team_season_stats").fetchone() == (20,))
            if dataset.provider:
                return (info.get("source") == dataset.provider and info.get("name") == dataset.name
                        and con.execute("""SELECT count(DISTINCT frame_id), min(match_id), max(match_id)
                           FROM tracking_frames""").fetchone() == (100, *dataset.match_ids, *dataset.match_ids)
                        and con.execute("SELECT count(*) FROM tracking_frames WHERE x_source BETWEEN 0 AND 1 AND y_source BETWEEN 0 AND 1").fetchone()[0] > 0)
            if info.get("source") != "StatsBomb Open Data":
                return False
            fixtures = con.execute("SELECT match_id FROM event_matches ORDER BY match_id").fetchall()
            return (tuple(str(row[0]) for row in fixtures) == dataset.match_ids
                    and all(con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0
                            for table in ("events", "shots", "passes", "lineups")))
    except (duckdb.Error, OSError, ValueError, KeyError, TypeError):
        return False


def acquire(dataset):
    # Keep importer scratch files and its DuckDB output on the same filesystem as the registry.
    with TemporaryDirectory(prefix="restore-", dir=config.DATA) as directory:
        stage = Path(directory)
        env = {**os.environ, "PITCHIQ_PROCESSED_DIR": str(stage), "PITCHIQ_DATA_DIR": str(config.RAW.parent),
               "GEMINI_API_KEY": "", "PITCHIQ_DEMO_PASSWORD": "",
               "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        subprocess.run([sys.executable, str(config.ROOT / "scripts" / dataset.command[0]), *dataset.command[1:]],
                       cwd=config.ROOT, env=env, timeout=240 if len(dataset.match_ids) > 1 else 135, check=True)
        outputs = [path for path in stage.glob("*.duckdb") if matches_default(path, dataset)]
        if len(outputs) != 1:
            raise ValueError("Importer did not produce the expected dataset")
        path = outputs[0]
        destination = config.DATA / path.name
        os.replace(path, destination)
        return destination.stem


class Initialization:
    def __init__(self):
        self.lock = Lock()
        self.stop = Event()
        self.worker = None
        self.jobs = {}

    def status(self):
        with self.lock:
            jobs = [dict(job) for job in self.jobs.values()]
        return {"active": any(job["status"] in {"queued", "importing"} for job in jobs), "datasets": jobs}

    def start(self, *, private_only=False):
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.stop.clear()
            seed_path = Path(os.getenv("PITCHIQ_SEED_DIR", "/etc/secrets"))
            if private_only or any((seed_path / part).is_file() for part in seed_datasets.PARTS):
                self.jobs = {key: {"name": entry[0], "status": "queued"} for key, entry in seed_datasets.FILES.items()}
                self.worker = Thread(target=self.run, args=(seed_path,), name="default-datasets", daemon=True)
            else:
                self.jobs = {item.key: {"name": item.name, "status": "queued"} for item in CATALOG}
                self.worker = Thread(target=self.run, name="default-datasets", daemon=True)
            self.worker.start()

    def set_status(self, dataset, status, **fields):
        with self.lock:
            self.jobs[dataset.key].update(status=status, **fields)

    def run(self, seed_path=None):
        if seed_path is not None:
            seed_datasets.restore(seed_path, self.jobs, self.lock, self.stop)
            return
        for dataset in CATALOG:
            if self.stop.is_set():
                return
            try:
                config.DATA.mkdir(parents=True, exist_ok=True)
                self.set_status(dataset, "importing")
                existing = next((path for path in config.DATA.glob("*.duckdb") if matches_default(path, dataset)), None)
                if existing:
                    self.set_status(dataset, "ready", id=existing.stem)
                    continue
                if dataset.key == "epl-2324" and os.getenv("PITCHIQ_ENABLE_EPL_DOWNLOAD") != "1":
                    self.set_status(dataset, "disabled", detail="Hosted download requires permission from Football-Data.co.uk.")
                    continue
                dataset_id = acquire(dataset)
                self.set_status(dataset, "ready", id=dataset_id)
            except Exception as exc:
                log.warning("Could not restore %s (%s)", dataset.key, type(exc).__name__)
                self.set_status(dataset, "unavailable", detail="The demo dataset could not be restored on this startup.")


initialization = Initialization()
