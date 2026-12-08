import datetime
from decimal import Decimal
import json
import math
import os
import subprocess
import sys
import time

import duckdb

from app.agent.metrics import definitions
from app.config import ROOT
from app.database.connection import dataset_path, open_readonly

def scalar(value):
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, str):
        return value[:4000]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return str(value)[:4000]

def records(con, sql, args=None):
    cursor = con.execute(sql, args or [])
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, map(scalar, row))) for row in cursor.fetchall()]

def metadata(con):
    return json.loads(con.execute("SELECT payload FROM dataset_metadata").fetchone()[0])

def quote(name):
    return '"' + name.replace('"', '""') + '"'

def inspect_schema(con, detailed=False):
    info = metadata(con)
    tables = {}
    for name in info["tables"]:
        columns = [{"name": row[0], "type": row[1]}
                   for row in con.execute(f"DESCRIBE SELECT * FROM {name}").fetchall()]
        count = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        if detailed and columns:
            covered = con.execute("SELECT " + ", ".join(f"COUNT({quote(c['name'])})" for c in columns) + f" FROM {name}").fetchone()
            for column, nonnull in zip(columns, covered):
                column["missing"] = count - nonnull
        tables[name] = {"columns": columns, "row_count": count}
    coverage = check_data_quality(con) if info["football"] else {}
    return {**info, "tables": tables, "metrics": definitions(coverage) if info["football"] else {}, "coverage": coverage}

def check_data_quality(con):
    from app.agent.metrics import METRICS
    expressions = ", ".join(
        f"SUM({key}_coverage)::BIGINT AS {key}_coverage, COUNT({key}) AS {key}_available_groups"
        for key in METRICS
    )
    return records(con, f"SELECT COALESCE(SUM(played),0)::BIGINT AS team_matches, {expressions} FROM team_season_stats")[0]

class QueryFailed(Exception):
    def __init__(self, recoverable=False):
        self.recoverable = recoverable

def execute_readonly_query(dataset_id, sql):
    path = dataset_path(dataset_id)
    start = time.perf_counter()
    env = dict(os.environ)
    env.pop('GEMINI_API_KEY', None)
    env['PYTHON_DOTENV_DISABLED'] = '1'
    try:
        process = subprocess.run([sys.executable, "-m", "app.database.worker", str(path)],
                                 input=sql, encoding="utf-8", capture_output=True,
                                 timeout=8, cwd=ROOT / "backend", env=env)
        if process.returncode:
            raise QueryFailed(process.returncode == 2)
        data = json.loads(process.stdout)
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        raise QueryFailed() from exc
    return {**data, "execution_time_ms": round((time.perf_counter() - start) * 1000)}

