"""
TraceIQ Schemas Module.

Standardized data schemas for Phase 1 (End-to-End Tracing) and future phases
(latency p50/p95/p99 analytics, cost tracking, RAGAS/deterministic evals,
and CI/CD regression gates).
"""

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ObservationType(str, Enum):
    """Observation types for Langfuse traces."""
    SPAN = "span"
    GENERATION = "generation"
    EVENT = "event"


class TokenUsage(BaseModel):
    """Token usage metrics extracted from the LLM response."""
    input: Optional[int] = Field(default=None, description="Input / prompt tokens")
    output: Optional[int] = Field(default=None, description="Output / completion tokens")
    total: Optional[int] = Field(default=None, description="Total tokens consumed")
    unit: str = Field(default="TOKENS", description="Unit of measurement")

    def to_langfuse_dict(self) -> Dict[str, int]:
        """Convert to dict compatible with Langfuse usage_details."""
        res: Dict[str, int] = {}
        if self.input is not None:
            res["input"] = self.input
        if self.output is not None:
            res["output"] = self.output
        if self.total is not None:
            res["total"] = self.total
        return res


class SourceCitationSchema(BaseModel):
    """Source document citation."""
    file: str
    page: Optional[int] = None


class RetrievedChunkSchema(BaseModel):
    """Serialized retrieved chunk representation."""
    content: str
    preview: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    page: Optional[int] = None


class RetrievalSpanMetadata(BaseModel):
    """Metadata recorded for the retrieval span observation."""
    query: str
    chunk_count: int
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    chunks_preview: List[str] = Field(default_factory=list)
    latency_ms: float = 0.0


class GenerationObservationMetadata(BaseModel):
    """Metadata recorded for the LLM generation observation."""
    model: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    latency_ms: float = 0.0


class RAGTraceRecord(BaseModel):
    """
    Complete trace summary for an end-to-end RAG request.
    Decoupled and structured for downstream evaluation, regression testing, and metrics.
    """
    trace_id: str
    created_at: str = Field(description="UTC ISO timestamp")
    project_name: str = "pdf-qna-assistant"
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    query: str
    retrieval_query: Optional[str] = None
    answer: Optional[str] = None
    contexts: List[str] = Field(default_factory=list)
    status: str = "success"  # "success" or "error"
    error: Optional[str] = None
    total_latency_ms: float = 0.0
    step_latencies: Dict[str, float] = Field(default_factory=dict)
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    input_cost_usd: float = 0.0
    output_cost_usd: float = 0.0
    total_cost_usd: float = 0.0
    model: Optional[str] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TraceIngestRequest(BaseModel):
    """Validated trace ingestion payload accepted by POST /traceiq/traces."""
    project_name: str = "pdf-qna-assistant"
    trace_id: Optional[str] = None
    created_at: Optional[str] = None
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    query: str
    retrieval_query: Optional[str] = None
    answer: Optional[str] = None
    contexts: List[str] = Field(default_factory=list)
    model: Optional[str] = None
    status: str = "success"
    error: Optional[str] = None
    total_latency_ms: float = 0.0
    step_latencies: Dict[str, float] = Field(default_factory=dict)
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    embedding_tokens: Optional[int] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TraceIngestResponse(BaseModel):
    """Response returned after ingesting and pricing a trace."""
    status: str = "ingested"
    trace_id: str
    input_cost_usd: float = 0.0
    output_cost_usd: float = 0.0
    total_cost_usd: float = 0.0
    trace: RAGTraceRecord


class CostBreakdown(BaseModel):
    """Calculated cost metrics for an LLM generation or complete request."""
    model: str
    input_cost_usd: float = 0.0
    output_cost_usd: float = 0.0
    embedding_cost_usd: float = 0.0
    compute_cost_usd: float = 0.0
    total_cost_usd: float = 0.0
    rates_applied: Dict[str, float] = Field(default_factory=dict)


class LatencyPercentiles(BaseModel):
    """Statistical summary over raw latency samples."""
    p50: float = 0.0
    p95: float = 0.0
    p99: float = 0.0
    avg: float = 0.0
    min: float = 0.0
    max: float = 0.0
    sample_count: int = 0


class LatencyMetricsResponse(BaseModel):
    """Aggregated latency analytics for a given time window."""
    window: str
    sample_count: int
    overall: LatencyPercentiles
    by_component: Dict[str, LatencyPercentiles] = Field(default_factory=dict)
    top_slowest: List[Dict[str, Any]] = Field(default_factory=list)


class DailyCostPoint(BaseModel):
    """Single day point in cost trends."""
    date: str
    cost_usd: float
    requests: int
    total_tokens: int


class CostMetricsResponse(BaseModel):
    """Aggregated cost and token analytics for a given time window."""
    window: str
    total_requests: int
    total_cost_usd: float
    avg_cost_per_request: float
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    cost_by_model: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    cost_by_session: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    daily_cost_trend: List[DailyCostPoint] = Field(default_factory=list)
    most_expensive_requests: List[Dict[str, Any]] = Field(default_factory=list)
    daily_budget_usd: float
    current_daily_spend_usd: float
    budget_alert: bool
