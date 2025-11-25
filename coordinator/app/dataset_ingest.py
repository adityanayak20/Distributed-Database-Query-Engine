from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import List, Sequence, Any

from .db import get_shard_connections, get_baseline_connection
from .hashing import stable_hash
from .metadata import DatasetMetadata, Column, save_metadata


def sanitize_column_name(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"[^a-z0-9_]+", "_", name)
    if not name:
        name = "col"
    if name[0].isdigit():
        name = "c_" + name
    return name


def infer_column_types(sample_rows: List[Sequence[str]], num_cols: int) -> List[str]:
    types: List[str] = ["BIGINT"] * num_cols
    for c in range(num_cols):
        col_type = "BIGINT"
        for row in sample_rows:
            if c >= len(row):
                continue
            v = row[c].strip()
            if v == "":
                continue
            try:
                int(v)
                continue
            except ValueError:
                try:
                    float(v)
                    col_type = "DOUBLE PRECISION"
                    continue
                except ValueError:
                    col_type = "TEXT"
                    break
        types[c] = col_type
    return types


def build_create_table_sql(metadata: DatasetMetadata, for_baseline: bool) -> str:
    parts: list[str] = []
    # id column first
    if for_baseline:
        parts.append("id BIGSERIAL PRIMARY KEY")
    else:
        parts.append("id BIGINT PRIMARY KEY")
    # remaining columns
    for col in metadata.columns:
        if col.name == metadata.id_column:
            continue
        parts.append(f"{col.name} {col.type}")
    cols_sql = ", ".join(parts)
    return f"CREATE TABLE {metadata.table_name} ({cols_sql});"


def create_table_on_all_dbs(metadata: DatasetMetadata) -> None:
    shard_conns = get_shard_connections()
    baseline_conn = get_baseline_connection()

    # Drop existing tables
    drop_sql = f"DROP TABLE IF EXISTS {metadata.table_name};"
    for conn in shard_conns:
        with conn.cursor() as cur:
            cur.execute(drop_sql)
    with baseline_conn.cursor() as cur:
        cur.execute(drop_sql)

    # Create on baseline (with BIGSERIAL id)
    create_baseline_sql = build_create_table_sql(metadata, for_baseline=True)
    with baseline_conn.cursor() as cur:
        cur.execute(create_baseline_sql)

    # Create on shards (with BIGINT id)
    create_shard_sql = build_create_table_sql(metadata, for_baseline=False)
    for conn in shard_conns:
        with conn.cursor() as cur:
            cur.execute(create_shard_sql)


def build_insert_sqls(metadata: DatasetMetadata) -> tuple[str, str]:
    data_cols = [c.name for c in metadata.data_columns()]
    placeholders_data = ", ".join(["%s"] * len(data_cols))
    # baseline: id is auto via BIGSERIAL
    insert_baseline = (
        f"INSERT INTO {metadata.table_name} ({', '.join(data_cols)}) "
        f"VALUES ({placeholders_data}) RETURNING {metadata.id_column};"
    )
    # shards: explicit id
    cols_with_id = [metadata.id_column] + data_cols
    placeholders_all = ", ".join(["%s"] * len(cols_with_id))
    insert_shard = (
        f"INSERT INTO {metadata.table_name} ({', '.join(cols_with_id)}) "
        f"VALUES ({placeholders_all});"
    )
    return insert_baseline, insert_shard


def convert_row_values(row: Sequence[str], metadata: DatasetMetadata) -> List[Any]:
    # Only dataset columns (id is generated)
    data_cols = metadata.data_columns()
    values: List[Any] = []
    for idx, col in enumerate(data_cols):
        v = row[idx].strip() if idx < len(row) else ""
        if v == "":
            values.append(None)
            continue
        if col.type == "BIGINT":
            try:
                values.append(int(v))
            except ValueError:
                values.append(None)
        elif col.type == "DOUBLE PRECISION":
            try:
                values.append(float(v))
            except ValueError:
                values.append(None)
        else:
            values.append(v)
    return values


def ingest_csv(csv_path: Path, table_name: str = "dataset") -> DatasetMetadata:
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    shard_conns = get_shard_connections()
    baseline_conn = get_baseline_connection()

    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            raise RuntimeError("CSV file is empty")

        raw_cols = [h.strip() for h in header]
        data_col_names = [sanitize_column_name(h) for h in raw_cols]
        # id column is added separately
        sample_rows: List[Sequence[str]] = []
        for i, row in enumerate(reader):
            sample_rows.append(row)
            if i >= 999:
                break

        col_types = infer_column_types(sample_rows, len(data_col_names))
        columns = [Column(name="id", type="BIGINT")] + [
            Column(name=n, type=t) for n, t in zip(data_col_names, col_types)
        ]
        metadata = DatasetMetadata(
            table_name=table_name,
            columns=columns,
            partition_column="id",
            id_column="id",
        )

        # (Re)create tables
        create_table_on_all_dbs(metadata)
        insert_baseline_sql, insert_shard_sql = build_insert_sqls(metadata)

        # Insert sample rows + rest
        def insert_row(row_values: Sequence[str]) -> None:
            values = convert_row_values(row_values, metadata)
            data_cols = metadata.data_columns()

            # Insert into baseline, get id
            with baseline_conn.cursor() as cur:
                cur.execute(insert_baseline_sql, values)
                new_id = cur.fetchone()[0]

            shard_index = stable_hash(str(new_id)) % len(shard_conns)
            shard_conn = shard_conns[shard_index]
            # Insert into shard
            cols_with_id = [metadata.id_column] + [c.name for c in data_cols]
            shard_values = [new_id] + values
            with shard_conn.cursor() as cur:
                cur.execute(insert_shard_sql, shard_values)

        # Insert the rows we already read
        for row in sample_rows:
            insert_row(row)

        # Continue with remaining rows in the same file
        for row in reader:
            insert_row(row)

    save_metadata(metadata)
    return metadata
