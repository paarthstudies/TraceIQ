"""
TraceIQ: Observability, Tracing, and Evaluation Suite for RAG Systems.

Phase 1 provides decoupled End-to-End Tracing with modern Langfuse SDK,
automatic no-op fallback, token usage extraction, and latency profiling.
"""

import os
import sys

# Only append user site-packages as fallback if active venv lacks pydantic_core
try:
    import pydantic_core  # noqa: F401
except (ImportError, OSError):
    _user_site = os.path.expanduser(r"~\AppData\Roaming\Python\Python310\site-packages")
    if os.path.isdir(_user_site) and _user_site not in sys.path:
        sys.path.append(_user_site)

from traceiq.config import TraceIQConfig, get_config, is_langfuse_enabled
from traceiq.evals import (
    evaluate_ragas,
    evaluate_ragas_async,
    get_quality_metrics,
    run_deterministic_checks,
    run_evaluation,
    run_evaluation_async,
)
from traceiq.metrics import (
    compute_exact_percentiles,
    get_cost_metrics,
    get_latency_metrics,
)
from traceiq.pricing import (
    calculate_request_cost,
    get_model_rates,
    load_model_pricing,
    register_model_pricing,
)
from traceiq.regression import (
    DEFAULT_GOLDEN_DATASET_PATH,
    create_baseline_async,
    diagnose_root_causes,
    load_baseline_snapshot,
    load_golden_dataset,
    run_regression,
    run_regression_async,
    save_baseline_snapshot,
    save_golden_dataset,
)
from traceiq.router import router as traceiq_router
from traceiq.schemas import (
    CostBreakdown,
    CostMetricsResponse,
    DailyCostPoint,
    GenerationObservationMetadata,
    LatencyMetricsResponse,
    LatencyPercentiles,
    ObservationType,
    QualityMetricsResponse,
    RAGTraceRecord,
    RagasScores,
    RetrievedChunkSchema,
    RetrievalSpanMetadata,
    SourceCitationSchema,
    TokenUsage,
    TraceIngestRequest,
    TraceIngestResponse,
    DeterministicCheckResult,
    DeterministicEvalSummary,
    EvalRecord,
    EvalRunRequest,
    GoldenTestCase,
    CandidateItemResponse,
    RegressionThresholds,
    BaselineItemResult,
    BaselineSnapshot,
    RootCauseFinding,
    RegressionBaselineRequest,
    RegressionRunRequest,
    RegressionRunResult,
)
from traceiq.storage import TraceStorage, get_storage
from traceiq.tracing import (
    export_trace_async,
    extract_model_name,
    extract_token_usage,
    flush_traces,
    get_client,
    propagate_attributes,
    shutdown_tracing,
    trace_generation,
    trace_rag_request,
    trace_retrieval,
)

__version__ = "0.4.0"

__all__ = [
    # Core client and lifecycle
    "get_client",
    "propagate_attributes",
    "flush_traces",
    "shutdown_tracing",
    "export_trace_async",
    # Context managers
    "trace_rag_request",
    "trace_retrieval",
    "trace_generation",
    # Metadata and token extractors
    "extract_token_usage",
    "extract_model_name",
    # Config
    "TraceIQConfig",
    "get_config",
    "is_langfuse_enabled",
    # Pricing
    "calculate_request_cost",
    "load_model_pricing",
    "register_model_pricing",
    "get_model_rates",
    # Storage
    "TraceStorage",
    "get_storage",
    # Metrics
    "compute_exact_percentiles",
    "get_latency_metrics",
    "get_cost_metrics",
    # Router
    "traceiq_router",
    # Schemas
    "ObservationType",
    "TokenUsage",
    "SourceCitationSchema",
    "RetrievedChunkSchema",
    "RetrievalSpanMetadata",
    "GenerationObservationMetadata",
    "RAGTraceRecord",
    "CostBreakdown",
    "LatencyPercentiles",
    "LatencyMetricsResponse",
    "DailyCostPoint",
    "CostMetricsResponse",
    "TraceIngestRequest",
    "TraceIngestResponse",
    # Evals (Phase 3)
    "run_deterministic_checks",
    "evaluate_ragas",
    "evaluate_ragas_async",
    "run_evaluation",
    "run_evaluation_async",
    "get_quality_metrics",
    "DeterministicCheckResult",
    "DeterministicEvalSummary",
    "RagasScores",
    "EvalRunRequest",
    "EvalRecord",
    "QualityMetricsResponse",
    # Regression & CI Gate (Phase 4)
    "DEFAULT_GOLDEN_DATASET_PATH",
    "load_golden_dataset",
    "save_golden_dataset",
    "save_baseline_snapshot",
    "load_baseline_snapshot",
    "create_baseline_async",
    "run_regression_async",
    "run_regression",
    "diagnose_root_causes",
    "GoldenTestCase",
    "CandidateItemResponse",
    "RegressionThresholds",
    "BaselineItemResult",
    "BaselineSnapshot",
    "RootCauseFinding",
    "RegressionBaselineRequest",
    "RegressionRunRequest",
    "RegressionRunResult",
]
