from __future__ import annotations

from functools import lru_cache
from typing import List

import psycopg2
from psycopg2.extensions import connection as PGConnection

from .config import SHARD_DSNS, BASELINE_DSN


def _connect(dsn: str) -> PGConnection:
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


@lru_cache
def get_shard_connections() -> List[PGConnection]:
    return [_connect(dsn) for dsn in SHARD_DSNS]


@lru_cache
def get_baseline_connection() -> PGConnection:
    return _connect(BASELINE_DSN)
