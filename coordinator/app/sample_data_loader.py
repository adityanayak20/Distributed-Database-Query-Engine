from __future__ import annotations

from pathlib import Path

from .config import DATA_DIR
from .metadata import load_metadata
from .dataset_ingest import ingest_csv


def main() -> None:
    meta = load_metadata()
    if meta is not None:
        print("Metadata already exists, skipping sample data load.")
        return

    sample_path: Path = DATA_DIR / "sample_orders.csv"
    if not sample_path.exists():
        print(f"No sample dataset found at {sample_path}, skipping.")
        return

    print(f"Loading sample dataset from {sample_path}...")
    ingest_csv(sample_path, table_name="orders")
    print("Sample dataset loaded.")


if __name__ == "__main__":
    main()
