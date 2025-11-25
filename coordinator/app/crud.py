from __future__ import annotations

from typing import Dict, Any, Optional, List

from .db import get_shard_connections, get_baseline_connection
from .hashing import stable_hash
from .metadata import load_metadata, DatasetMetadata


def _get_metadata_or_raise() -> DatasetMetadata:
    meta = load_metadata()
    if meta is None:
        raise RuntimeError("No dataset is loaded. Upload a CSV or load the sample dataset first.")
    return meta


def _shard_index_for_id(row_id: int, metadata: DatasetMetadata) -> int:
    return stable_hash(str(row_id)) % metadata.shard_count


def create_row(data: Dict[str, Any]) -> Dict[str, Any]:
    metadata = _get_metadata_or_raise()
    baseline_conn = get_baseline_connection()
    shard_conns = get_shard_connections()

    data_cols = [c.name for c in metadata.data_columns()]
    values: List[Any] = [data.get(col) for col in data_cols]

    placeholders = ", ".join(["%s"] * len(data_cols))
    insert_baseline = (
        f"INSERT INTO {metadata.table_name} ({', '.join(data_cols)}) "
        f"VALUES ({placeholders}) RETURNING {metadata.id_column};"
    )

    with baseline_conn.cursor() as cur:
        cur.execute(insert_baseline, values)
        new_id = cur.fetchone()[0]

    shard_index = _shard_index_for_id(new_id, metadata)
    shard_conn = shard_conns[shard_index]
    cols_with_id = [metadata.id_column] + data_cols
    placeholders_all = ", ".join(["%s"] * len(cols_with_id))
    insert_shard = (
        f"INSERT INTO {metadata.table_name} ({', '.join(cols_with_id)}) "
        f"VALUES ({placeholders_all});"
    )
    with shard_conn.cursor() as cur:
        cur.execute(insert_shard, [new_id] + values)

    row = {"id": new_id}
    row.update({col: val for col, val in zip(data_cols, values)})
    return row


def get_row(row_id: int) -> Optional[Dict[str, Any]]:
    metadata = _get_metadata_or_raise()
    shard_index = _shard_index_for_id(row_id, metadata)
    shard_conn = get_shard_connections()[shard_index]

    sql = f"SELECT * FROM {metadata.table_name} WHERE {metadata.id_column} = %s;"
    with shard_conn.cursor() as cur:
        cur.execute(sql, (row_id,))
        res = cur.fetchone()
        if res is None:
            return None
        cols = [c[0] for c in cur.description]
        return {col: val for col, val in zip(cols, res)}


def update_row(row_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    metadata = _get_metadata_or_raise()
    shard_index = _shard_index_for_id(row_id, metadata)
    shard_conn = get_shard_connections()[shard_index]
    baseline_conn = get_baseline_connection()

    all_cols = [c.name for c in metadata.data_columns()]
    updatable_cols = [col for col in all_cols if col in data]
    if not updatable_cols:
        return get_row(row_id)

    set_clause = ", ".join(f"{col} = %s" for col in updatable_cols)
    values = [data[col] for col in updatable_cols] + [row_id]

    sql = f"UPDATE {metadata.table_name} SET {set_clause} WHERE {metadata.id_column} = %s;"

    with baseline_conn.cursor() as cur:
        cur.execute(sql, values)
    with shard_conn.cursor() as cur:
        cur.execute(sql, values)

    return get_row(row_id)


def delete_row(row_id: int) -> bool:
    metadata = _get_metadata_or_raise()
    shard_index = _shard_index_for_id(row_id, metadata)
    shard_conn = get_shard_connections()[shard_index]
    baseline_conn = get_baseline_connection()

    sql = f"DELETE FROM {metadata.table_name} WHERE {metadata.id_column} = %s;"

    with baseline_conn.cursor() as cur:
        cur.execute(sql, (row_id,))
        baseline_deleted = cur.rowcount > 0

    with shard_conn.cursor() as cur:
        cur.execute(sql, (row_id,))
        shard_deleted = cur.rowcount > 0

    return baseline_deleted and shard_deleted
