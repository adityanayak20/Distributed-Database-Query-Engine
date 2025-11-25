from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Dict, Any

from .config import METADATA_PATH, SHARD_COUNT


@dataclass
class Column:
    name: str
    type: str  # SQL type


@dataclass
class DatasetMetadata:
    table_name: str
    columns: List[Column]
    partition_column: str
    id_column: str = "id"
    shard_count: int = SHARD_COUNT

    def to_dict(self) -> Dict[str, Any]:
        return {
            "table_name": self.table_name,
            "columns": [asdict(c) for c in self.columns],
            "partition_column": self.partition_column,
            "id_column": self.id_column,
            "shard_count": self.shard_count,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DatasetMetadata":
        cols = [Column(**c) for c in data["columns"]]
        return cls(
            table_name=data["table_name"],
            columns=cols,
            partition_column=data["partition_column"],
            id_column=data.get("id_column", "id"),
            shard_count=data.get("shard_count", SHARD_COUNT),
        )

    def data_columns(self) -> List[Column]:
        return [c for c in self.columns if c.name != self.id_column]


def save_metadata(metadata: DatasetMetadata, path: Path | None = None) -> None:
    p = path or METADATA_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    import json

    with p.open("w", encoding="utf-8") as f:
        json.dump(metadata.to_dict(), f, indent=2)


def load_metadata(path: Path | None = None) -> DatasetMetadata | None:
    p = path or METADATA_PATH
    if not p.exists():
        return None
    import json

    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return DatasetMetadata.from_dict(data)
