import hashlib


def stable_hash(value: str) -> int:
    """Deterministic hash for partitioning. Same input -> same integer across runs."""
    h = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return int(h, 16)
