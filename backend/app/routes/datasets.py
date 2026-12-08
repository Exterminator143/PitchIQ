import duckdb
from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app import config
from app.database.connection import dataset_path, open_readonly
from app.default_datasets import initialization
from app.database.ingestion import ingest
from app.database.queries import inspect_schema, metadata, records

router = APIRouter(prefix="/api/datasets")

@router.get("/initialization")
def dataset_initialization():
    return initialization.status()


@router.get("")
def list_datasets():
    datasets = []
    for path in sorted(config.DATA.glob("*.duckdb")):
        try:
            with open_readonly(dataset_path(path.stem)) as con:
                datasets.append(metadata(con))
        except (duckdb.Error, HTTPException, OSError, ValueError):
            continue
    return sorted(datasets, key=lambda row: (row["id"] != "epl-2324", row["name"].casefold()))

@router.post("/upload", status_code=201)
async def upload(file: UploadFile = File(...)):
    if file.content_type not in {"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel", "application/octet-stream"}:
        raise HTTPException(415, "Upload a UTF-8 CSV file.")
    raw = await file.read(config.MAX_UPLOAD + 1)
    if len(raw) > config.MAX_UPLOAD:
        raise HTTPException(413, "CSV exceeds 10 MB.")
    try:
        return await run_in_threadpool(ingest, raw, file.filename)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, duckdb.Error) as exc:
        raise HTTPException(422, "The CSV could not be imported.") from exc

@router.get("/{dataset_id}/schema")
def schema(dataset_id: str):
    with open_readonly(dataset_path(dataset_id)) as con:
        return inspect_schema(con, detailed=True)

@router.get("/{dataset_id}/preview")
def preview(dataset_id: str, table: str | None = None):
    with open_readonly(dataset_path(dataset_id)) as con:
        tables = metadata(con)["tables"]
        name = table or tables[0]
        if name not in tables:
            raise HTTPException(404, "Table not found.")
        rows = records(con, f"SELECT * FROM {name} LIMIT 15")
        return {"table": name, "columns": list(rows[0]) if rows else [], "rows": rows}
