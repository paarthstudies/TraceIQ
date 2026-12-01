"""
TraceIQ Phase 4 Regression Testing & CI/CD Gate Package.
"""

from traceiq.regression.baseline import (
    DEFAULT_GOLDEN_DATASET_PATH,
    load_baseline_snapshot,
    load_golden_dataset,
    save_baseline_snapshot,
    save_golden_dataset,
)
from traceiq.regression.engine import (
    create_baseline_async,
    diagnose_root_causes,
    run_regression,
    run_regression_async,
)

__all__ = [
    "DEFAULT_GOLDEN_DATASET_PATH",
    "load_golden_dataset",
    "save_golden_dataset",
    "save_baseline_snapshot",
    "load_baseline_snapshot",
    "create_baseline_async",
    "run_regression_async",
    "run_regression",
    "diagnose_root_causes",
]
