import re

import duckdb
from fastapi import HTTPException

from app import config

SETTINGS = {
    "enable_external_access": "false",
    "autoload_known_extensions": "false",
    "autoinstall_known_extensions": "false",
    "allow_unsigned_extensions": "false",
    "threads": "2",
    "memory_limit": "192MB",
    "max_temp_directory_size": "0B",
    "lock_configuration": "true",
}

def dataset_path(dataset_id):
    if not re.fullmatch(r"(?:epl-2324|[0-9a-f]{32})", dataset_id):
        raise HTTPException(404, "Dataset not found.")
    path = config.DATA / f"{dataset_id}.duckdb"
    if not path.is_file():
        raise HTTPException(404, "Dataset not found.")
    return path

def open_readonly(path):
    return duckdb.connect(str(path), read_only=True, config=SETTINGS)

