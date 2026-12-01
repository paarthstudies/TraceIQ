"""
TraceIQ: Observability, Tracing, and Evaluation Suite for RAG Systems.

Phase 1 provides decoupled End-to-End Tracing with modern Langfuse SDK,
automatic no-op fallback, token usage extraction, and latency profiling.
"""

import os
import sys

# Ensure user site-packages are discovered on environments with strict AppLocker/WDAC policies
_user_site = os.path.expanduser(r"~\AppData\Roaming\Python\Python310\site-packages")
if os.path.isdir(_user_site) and _user_site not in sys.path:
    sys.path.insert(0, _user_site)

from traceiq.config import TraceIQConfig, get_config, is_langfuse_enabled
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
from traceiq.router import router as traceiq_router
from traceiq.schemas import (
    CostBreakdown,
    CostMetricsResponse,
    DailyCostPoint,
    GenerationObservationMetadata,
    LatencyMetricsResponse,
    LatencyPercentiles,
    ObservationType,
    RAGTraceRecord,
    RetrievedChunkSchema,
    RetrievalSpanMetadata,
    SourceCitationSchema,
    TokenUsage,
    TraceIngestRequest,
    TraceIngestResponse,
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

__version__ = "0.2.0"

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
]
