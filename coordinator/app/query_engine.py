from __future__ import annotations

import re
from dataclasses import dataclass
from time import perf_counter
from typing import Optional, List, Any, Dict, Tuple

from .db import get_shard_connections, get_baseline_connection
from .metadata import DatasetMetadata
from .hashing import stable_hash


@dataclass
class ParsedQuery:
    sql: str
    table: str
    where_column: Optional[str]
    where_operator: Optional[str]
    where_value: Optional[str]
    is_count_agg: bool


@dataclass
class QueryExecutionResult:
    engine: str
    elapsed_ms: float
    rows: List[Tuple[Any, ...]]
    columns: List[str]

    def to_dict(self, include_rows: bool = True, max_rows: int = 50) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "engine": self.engine,
            "elapsed_ms": self.elapsed_ms,
            "row_count": len(self.rows),
        }
        if include_rows:
            data["columns"] = self.columns
            sample = self.rows[: max_rows if max_rows is not None else len(self.rows)]
            data["rows"] = [list(r) for r in sample]
        return data


def parse_sql(sql: str, metadata: DatasetMetadata) -> ParsedQuery:
    original_sql = sql.strip().rstrip(";")
    lowered = original_sql.lower()
    if not lowered.startswith("select "):
        raise ValueError("Only SELECT queries are supported in this demo engine.")

    m_table = re.search(r"\bfrom\s+([a-zA-Z_][a-zA-Z0-9_]*)", lowered)
    if not m_table:
        raise ValueError("Could not find FROM <table> in SQL.")
    table = m_table.group(1)
    if table != metadata.table_name.lower():
        raise ValueError(f"Query must target table '{metadata.table_name}'. Got '{table}'.")

    m_where = re.search(r"\bwhere\b(.+)", lowered)
    where_col = where_op = where_val = None
    if m_where:
        cond = m_where.group(1).strip()
        # Single condition: col = value / col > value / col < value
        m_cond = re.match(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*(=|>|<)\s*(.+)", cond)
        if m_cond:
            where_col = m_cond.group(1)
            where_op = m_cond.group(2)
            raw_val = m_cond.group(3).strip()
            # Strip trailing stuff like ORDER BY (very naive)
            raw_val = re.split(r"\border\b", raw_val)[0].strip()
            raw_val = raw_val.rstrip(";")
            if raw_val.startswith("'") and raw_val.endswith("'"):
                raw_val = raw_val[1:-1]
            where_val = raw_val

    is_count = "count(*)" in lowered

    return ParsedQuery(
        sql=original_sql,
        table=metadata.table_name,
        where_column=where_col,
        where_operator=where_op,
        where_value=where_val,
        is_count_agg=is_count,
    )


def choose_shards(parsed: ParsedQuery, metadata: DatasetMetadata, optimized: bool) -> List[int]:
    num_shards = metadata.shard_count
    if not optimized:
        return list(range(num_shards))

    if parsed.where_column is None:
        return list(range(num_shards))
    if parsed.where_column.lower() != metadata.partition_column.lower():
        return list(range(num_shards))
    if parsed.where_operator != "=" or parsed.where_value is None:
        return list(range(num_shards))

    shard_index = stable_hash(str(parsed.where_value)) % num_shards
    return [shard_index]


def execute_distributed(sql: str, parsed: ParsedQuery, metadata: DatasetMetadata, optimized: bool) -> QueryExecutionResult:
    conns = get_shard_connections()
    shard_indexes = choose_shards(parsed, metadata, optimized)
    rows: List[Tuple[Any, ...]] = []
    columns: List[str] = []
    start = perf_counter()

    if parsed.is_count_agg:
        total = 0
        for idx in shard_indexes:
            conn = conns[idx]
            with conn.cursor() as cur:
                cur.execute(sql)
                res = cur.fetchone()
                if res and res[0] is not None:
                    total += int(res[0])
        elapsed = (perf_counter() - start) * 1000.0
        return QueryExecutionResult(
            engine="distributed_optimized" if optimized else "distributed_naive",
            elapsed_ms=elapsed,
            rows=[(total,)],
            columns=["count"],
        )

    for idx in shard_indexes:
        conn = conns[idx]
        with conn.cursor() as cur:
            cur.execute(sql)
            fetched = cur.fetchall()
            if not columns and cur.description:
                columns = [c[0] for c in cur.description]
            rows.extend(fetched)

    elapsed = (perf_counter() - start) * 1000.0
    return QueryExecutionResult(
        engine="distributed_optimized" if optimized else "distributed_naive",
        elapsed_ms=elapsed,
        rows=rows,
        columns=columns,
    )


def execute_baseline(sql: str, parsed: ParsedQuery, metadata: DatasetMetadata) -> QueryExecutionResult:
    conn = get_baseline_connection()
    rows: List[Tuple[Any, ...]] = []
    columns: List[str] = []
    start = perf_counter()

    with conn.cursor() as cur:
        cur.execute(sql)
        if parsed.is_count_agg:
            res = cur.fetchone()
            total = int(res[0]) if res and res[0] is not None else 0
            elapsed = (perf_counter() - start) * 1000.0
            return QueryExecutionResult(
                engine="baseline",
                elapsed_ms=elapsed,
                rows=[(total,)],
                columns=["count"],
            )
        fetched = cur.fetchall()
        if cur.description:
            columns = [c[0] for c in cur.description]
        rows.extend(fetched)

    elapsed = (perf_counter() - start) * 1000.0
    return QueryExecutionResult(
        engine="baseline",
        elapsed_ms=elapsed,
        rows=rows,
        columns=columns,
    )


def execute_sql(sql: str, mode: str, metadata: DatasetMetadata) -> Dict[str, Any]:
    parsed = parse_sql(sql, metadata)
    if mode == "distributed_optimized":
        res = execute_distributed(sql, parsed, metadata, optimized=True)
        return res.to_dict(include_rows=True)
    if mode == "distributed_naive":
        res = execute_distributed(sql, parsed, metadata, optimized=False)
        return res.to_dict(include_rows=True)
    if mode == "baseline":
        res = execute_baseline(sql, parsed, metadata)
        return res.to_dict(include_rows=True)
    if mode == "compare":
        optimized = execute_distributed(sql, parsed, metadata, optimized=True)
        baseline = execute_baseline(sql, parsed, metadata)
        naive = execute_distributed(sql, parsed, metadata, optimized=False)
        return {
            "query": sql,
            "distributed_optimized": optimized.to_dict(include_rows=False),
            "distributed_naive": naive.to_dict(include_rows=False),
            "baseline": baseline.to_dict(include_rows=False),
        }
    raise ValueError(f"Unknown mode '{mode}'")
