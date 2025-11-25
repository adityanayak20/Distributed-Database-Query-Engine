from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import DATA_DIR
from .metadata import load_metadata
from .dataset_ingest import ingest_csv
from .db import get_baseline_connection
from .models import DatasetInfo, SQLQueryRequest, RowCreateRequest, RowUpdateRequest
from .query_engine import execute_sql
from . import crud
from . import benchmark as benchmark_module


app = FastAPI(title="Custom Distributed DBMS & Query Engine", version="0.1.0")

static_dir = Path(__file__).resolve().parent.parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", include_in_schema=False)
def index() -> Any:
    index_file = static_dir / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"message": "Distributed DBMS API is running."}


@app.get("/health")
def health() -> Dict[str, Any]:
    meta = load_metadata()
    return {
        "status": "ok",
        "dataset_loaded": meta is not None,
    }


@app.get("/dataset", response_model=DatasetInfo)
def get_dataset_info() -> DatasetInfo:
    meta = load_metadata()
    if meta is None:
        raise HTTPException(status_code=404, detail="No dataset loaded.")
    conn = get_baseline_connection()
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {meta.table_name};")
        count = cur.fetchone()[0]
    return DatasetInfo(
        table_name=meta.table_name,
        columns=[c.name for c in meta.columns],
        partition_column=meta.partition_column,
        row_count_estimate=count,
    )


@app.post("/dataset/upload")
async def upload_dataset(file: UploadFile = File(...)) -> Dict[str, Any]:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported.")
    dest = DATA_DIR / "uploaded_dataset.csv"
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with dest.open("wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)

    meta = ingest_csv(dest, table_name="dataset")
    return {
        "message": "Dataset uploaded and ingested.",
        "table_name": meta.table_name,
        "columns": [c.name for c in meta.columns],
        "partition_column": meta.partition_column,
    }


@app.post("/dataset/load-sample")
def load_sample_dataset() -> Dict[str, Any]:
    sample_path = DATA_DIR / "sample_orders.csv"
    if not sample_path.exists():
        raise HTTPException(status_code=404, detail=f"Sample dataset not found at {sample_path}")
    meta = ingest_csv(sample_path, table_name="orders")
    return {
        "message": "Sample dataset loaded.",
        "table_name": meta.table_name,
        "columns": [c.name for c in meta.columns],
    }


@app.get("/rows")
def list_rows(limit: int = 50) -> Dict[str, Any]:
    meta = load_metadata()
    if meta is None:
        raise HTTPException(status_code=404, detail="No dataset loaded.")
    conn = get_baseline_connection()
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {meta.table_name} LIMIT %s;", (limit,))
        rows = cur.fetchall()
        cols = [c[0] for c in cur.description]
    return {
        "engine": "baseline",
        "columns": cols,
        "rows": [list(r) for r in rows],
    }


@app.post("/rows")
def create_row(body: RowCreateRequest) -> Dict[str, Any]:
    try:
        row = crud.create_row(body.data)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"row": row}


@app.get("/rows/{row_id}")
def get_row(row_id: int) -> Dict[str, Any]:
    try:
        row = crud.get_row(row_id)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if row is None:
        raise HTTPException(status_code=404, detail="Row not found.")
    return {"row": row}


@app.put("/rows/{row_id}")
def update_row(row_id: int, body: RowUpdateRequest) -> Dict[str, Any]:
    try:
        row = crud.update_row(row_id, body.data)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if row is None:
        raise HTTPException(status_code=404, detail="Row not found.")
    return {"row": row}


@app.delete("/rows/{row_id}")
def delete_row(row_id: int) -> Dict[str, Any]:
    try:
        deleted = crud.delete_row(row_id)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not deleted:
        raise HTTPException(status_code=404, detail="Row not found.")
    return {"deleted": True}


@app.post("/query/execute")
def execute_query(body: SQLQueryRequest) -> Dict[str, Any]:
    meta = load_metadata()
    if meta is None:
        raise HTTPException(status_code=400, detail="No dataset loaded.")
    try:
        result = execute_sql(body.sql, body.mode, meta)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result


@app.post("/benchmark/full-scan")
def full_scan_benchmark(iterations: int = 5) -> Dict[str, Any]:
    try:
        return benchmark_module.run_full_scan_benchmark(iterations=iterations)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/benchmark/pruning")
def pruning_benchmark(iterations: int = 5) -> Dict[str, Any]:
    try:
        return benchmark_module.run_pruning_benchmark(iterations=iterations)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
