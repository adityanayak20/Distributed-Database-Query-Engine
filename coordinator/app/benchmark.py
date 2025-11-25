from __future__ import annotations

from typing import Dict, Any

from .metadata import load_metadata
from .db import get_baseline_connection
from .query_engine import execute_sql


def run_full_scan_benchmark(iterations: int = 5) -> Dict[str, Any]:
    metadata = load_metadata()
    if metadata is None:
        raise RuntimeError("No dataset is loaded.")

    sql = f"SELECT COUNT(*) FROM {metadata.table_name};"
    engines = ["baseline", "distributed_naive", "distributed_optimized"]
    times: dict[str, list[float]] = {e: [] for e in engines}

    for _ in range(iterations):
        for engine in engines:
            res = execute_sql(sql, engine if engine != "baseline" else "baseline", metadata)
            times[engine].append(res["elapsed_ms"])

    metrics: Dict[str, Any] = {"query": sql, "iterations": iterations}
    for engine in engines:
        t = times[engine]
        avg = sum(t) / len(t) if t else 0.0
        metrics[engine] = {
            "avg_ms": avg,
            "runs": len(t),
        }
    return metrics


def run_pruning_benchmark(iterations: int = 5) -> Dict[str, Any]:
    metadata = load_metadata()
    if metadata is None:
        raise RuntimeError("No dataset is loaded.")

    conn = get_baseline_connection()
    with conn.cursor() as cur:
        cur.execute(f"SELECT {metadata.id_column} FROM {metadata.table_name} LIMIT 1;")
        row = cur.fetchone()
        if not row:
            raise RuntimeError("Dataset is empty.")
        sample_id = row[0]

    sql = f"SELECT * FROM {metadata.table_name} WHERE {metadata.partition_column} = {sample_id};"
    engines = ["baseline", "distributed_naive", "distributed_optimized"]
    times: dict[str, list[float]] = {e: [] for e in engines}

    for _ in range(iterations):
        for engine in engines:
            mode = engine if engine != "baseline" else "baseline"
            res = execute_sql(sql, mode, metadata)
            times[engine].append(res["elapsed_ms"])

    metrics: Dict[str, Any] = {
        "query": sql,
        "iterations": iterations,
        "note": "This benchmark highlights shard-pruning vs naive scatter across all shards.",
    }
    for engine in engines:
        t = times[engine]
        avg = sum(t) / len(t) if t else 0.0
        metrics[engine] = {
            "avg_ms": avg,
            "runs": len(t),
        }
    return metrics
