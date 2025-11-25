from __future__ import annotations

from typing import Literal, Dict, Any, Optional, List

from pydantic import BaseModel


class DatasetInfo(BaseModel):
    table_name: str
    columns: List[str]
    partition_column: str
    row_count_estimate: Optional[int] = None


class SQLQueryRequest(BaseModel):
    sql: str
    mode: Literal["distributed_optimized", "distributed_naive", "baseline", "compare"] = "distributed_optimized"


class RowCreateRequest(BaseModel):
    data: Dict[str, Any]


class RowUpdateRequest(BaseModel):
    data: Dict[str, Any]
