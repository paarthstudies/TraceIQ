"""
TraceIQ Regression Baseline & Golden Dataset Store.

Manages loading/saving golden test datasets (JSON) and persisting named
baseline snapshots in TraceStorage.
"""

import json
from pathlib import Path
from typing import List, Optional

from traceiq.schemas import BaselineSnapshot, GoldenTestCase
from traceiq.storage import get_storage

DEFAULT_GOLDEN_DATASET_PATH = (
    Path(__file__).resolve().parent.parent.parent / "datasets" / "golden_rag.json"
)


def load_golden_dataset(dataset_path: Optional[str] = None) -> List[GoldenTestCase]:
    """Load golden test cases from JSON file (defaults to datasets/golden_rag.json)."""
    path = Path(dataset_path) if dataset_path else DEFAULT_GOLDEN_DATASET_PATH
    if not path.is_file():
        raise FileNotFoundError(f"Golden dataset not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    if not isinstance(raw, list):
        raise ValueError(f"Golden dataset at {path} must be a JSON array.")

    return [GoldenTestCase(**item) for item in raw]


def save_golden_dataset(
    cases: List[GoldenTestCase], dataset_path: Optional[str] = None
) -> Path:
    """Save golden test cases to JSON file."""
    path = Path(dataset_path) if dataset_path else DEFAULT_GOLDEN_DATASET_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump([c.model_dump() for c in cases], f, indent=2)
    return path


def save_baseline_snapshot(snapshot: BaselineSnapshot) -> BaselineSnapshot:
    """Persist a named baseline snapshot to TraceStorage."""
    storage = get_storage()
    storage.save_baseline(snapshot)
    return snapshot


def load_baseline_snapshot(baseline_name: str = "main") -> Optional[BaselineSnapshot]:
    """Load a named baseline snapshot from TraceStorage."""
    storage = get_storage()
    raw = storage.get_baseline(baseline_name)
    if raw is None:
        return None
    return BaselineSnapshot(**raw)
