"""
TraceIQ: Observability, Tracing, and Evaluation Suite for RAG Systems.

Phase 1 provides decoupled End-to-End Tracing with modern Langfuse SDK,
automatic no-op fallback, token usage extraction, and latency profiling.
"""

from traceiq.config import TraceIQConfig, get_config, is_langfuse_enabled
from traceiq.schemas import (
    GenerationObservationMetadata,
    ObservationType,
    RAGTraceRecord,
    RetrievedChunkSchema,
    RetrievalSpanMetadata,
    SourceCitationSchema,
    TokenUsage,
)
from traceiq.tracing import (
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

__version__ = "0.1.0"

__all__ = [
    # Core client and lifecycle
    "get_client",
    "propagate_attributes",
    "flush_traces",
    "shutdown_tracing",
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
    # Schemas
    "ObservationType",
    "TokenUsage",
    "SourceCitationSchema",
    "RetrievedChunkSchema",
    "RetrievalSpanMetadata",
    "GenerationObservationMetadata",
    "RAGTraceRecord",
]
