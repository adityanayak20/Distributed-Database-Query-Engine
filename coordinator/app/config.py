from __future__ import annotations

import os
from pathlib import Path
from typing import List

def get_env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable {name}")
    return value

SHARD_COUNT: int = int(os.getenv("SHARD_COUNT", "2"))

SHARD_DSNS: List[str] = []
for i in range(1, SHARD_COUNT + 1):
    dsn = os.getenv(f"SHARD{i}_DSN")
    if not dsn:
        raise RuntimeError(f"Missing DSN for shard {i} (env SHARD{i}_DSN)")
    SHARD_DSNS.append(dsn)

BASELINE_DSN: str = get_env("BASELINE_DSN")

METADATA_PATH: Path = Path(os.getenv("METADATA_PATH", "/data/metadata.json"))
DATA_DIR: Path = Path(os.getenv("DATA_DIR", "/data"))
