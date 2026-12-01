"""
TraceIQ Phase 3 Evaluation Package.

Provides deterministic rule checks, RAGAS semantic evaluation,
evaluation orchestration, and windowed quality metrics.
"""

from traceiq.evals.deterministic import (
    check_ground_truth_match,
    check_non_empty_answer,
    check_required_citations,
    check_required_keywords,
    check_valid_json,
    run_deterministic_checks,
)
from traceiq.evals.engine import (
    get_quality_metrics,
    run_evaluation,
    run_evaluation_async,
)
from traceiq.evals.ragas_eval import (
    evaluate_ragas,
    evaluate_ragas_async,
)

__all__ = [
    "check_non_empty_answer",
    "check_required_citations",
    "check_valid_json",
    "check_ground_truth_match",
    "check_required_keywords",
    "run_deterministic_checks",
    "evaluate_ragas",
    "evaluate_ragas_async",
    "run_evaluation",
    "run_evaluation_async",
    "get_quality_metrics",
]
