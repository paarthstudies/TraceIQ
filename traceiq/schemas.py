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


class DeterministicCheckResult(BaseModel):
    """Outcome of a single deterministic quality rule."""
    check_name: str
    passed: bool
    skipped: bool = False
    score: Optional[float] = None
    details: Optional[str] = None


class DeterministicEvalSummary(BaseModel):
    """Aggregated outcome of all deterministic checks for one evaluation."""
    passed: bool
    pass_rate: float
    checks: Dict[str, DeterministicCheckResult] = Field(default_factory=dict)


class RagasScores(BaseModel):
    """RAGAS semantic evaluation scores (None when skipped or unavailable)."""
    faithfulness: Optional[float] = None
    answer_relevancy: Optional[float] = None
    context_precision: Optional[float] = None
    context_recall: Optional[float] = None
    hallucination: Optional[float] = None
    status: str = "completed"  # completed, partial, skipped, error
    errors: Dict[str, str] = Field(default_factory=dict)


class EvalRunRequest(BaseModel):
    """Request payload for POST /traceiq/eval/run."""
    trace_id: Optional[str] = None
    project_name: str = "pdf-qna-assistant"
    query: Optional[str] = None
    answer: Optional[str] = None
    contexts: Optional[List[str]] = None
    ground_truth: Optional[str] = None
    run_deterministic: bool = True
    run_ragas: bool = True
    require_citations: bool = False
    require_json: bool = False
    required_keywords: Optional[List[str]] = None


class EvalRecord(BaseModel):
    """Persisted evaluation result combining deterministic checks and RAGAS scores."""
    eval_id: str
    trace_id: Optional[str] = None
    created_at: str = Field(description="UTC ISO timestamp")
    project_name: str = "pdf-qna-assistant"
    query: str
    answer: Optional[str] = None
    contexts: List[str] = Field(default_factory=list)
    ground_truth: Optional[str] = None
    deterministic_passed: bool = True
    deterministic_pass_rate: float = 1.0
    deterministic_checks: Dict[str, DeterministicCheckResult] = Field(default_factory=dict)
    faithfulness: Optional[float] = None
    answer_relevancy: Optional[float] = None
    context_precision: Optional[float] = None
    context_recall: Optional[float] = None
    hallucination: Optional[float] = None
    ragas_status: str = "skipped"
    ragas_errors: Dict[str, str] = Field(default_factory=dict)
    eval_latency_ms: float = 0.0


class QualityMetricsResponse(BaseModel):
    """Windowed RAG quality summary for GET /traceiq/metrics/quality."""
    window: str
    total_evals: int
    deterministic_pass_rate: float = 0.0
    check_pass_rates: Dict[str, float] = Field(default_factory=dict)
    avg_faithfulness: Optional[float] = None
    avg_answer_relevancy: Optional[float] = None
    avg_context_precision: Optional[float] = None
    avg_context_recall: Optional[float] = None
    avg_hallucination: Optional[float] = None
    hallucination_rate: Optional[float] = None
    lowest_faithfulness_traces: List[Dict[str, Any]] = Field(default_factory=list)
    recent_evals: List[Dict[str, Any]] = Field(default_factory=list)


class GoldenTestCase(BaseModel):
    """Single golden test case for RAG regression evaluation."""
    id: str
    query: str
    ground_truth: Optional[str] = None
    expected_contexts: List[str] = Field(default_factory=list)
    require_citations: bool = False
    required_keywords: Optional[List[str]] = None


class CandidateItemResponse(BaseModel):
    """Candidate RAG output for a golden test case."""
    case_id: str
    query: str
    answer: Optional[str] = None
    contexts: List[str] = Field(default_factory=list)
    total_latency_ms: float = 0.0
    step_latencies: Dict[str, float] = Field(default_factory=dict)
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
    model: Optional[str] = None
    error: Optional[str] = None


class RegressionThresholds(BaseModel):
    """Configurable CI/CD pass/fail thresholds for regression gating."""
    min_faithfulness: Optional[float] = 0.70
    min_relevancy: Optional[float] = 0.70
    max_quality_drop: float = 0.10
    max_p95_latency_ms: Optional[float] = 3000.0
    max_cost_usd: Optional[float] = 0.10
    min_deterministic_pass_rate: float = 0.80


class BaselineItemResult(BaseModel):
    """Per-item evaluation and telemetry snapshot inside a baseline."""
    case_id: str
    query: str
    deterministic_passed: bool = True
    deterministic_pass_rate: float = 1.0
    faithfulness: Optional[float] = None
    answer_relevancy: Optional[float] = None
    context_precision: Optional[float] = None
    context_recall: Optional[float] = None
    hallucination: Optional[float] = None
    total_latency_ms: float = 0.0
    step_latencies: Dict[str, float] = Field(default_factory=dict)
    cost_usd: float = 0.0


class BaselineSnapshot(BaseModel):
    """Named baseline snapshot storing aggregated and per-item metrics."""
    baseline_name: str
    created_at: str = Field(description="UTC ISO timestamp")
    project_name: str = "pdf-qna-assistant"
    dataset_path: Optional[str] = None
    sample_count: int = 0
    avg_faithfulness: Optional[float] = None
    avg_relevancy: Optional[float] = None
    avg_context_precision: Optional[float] = None
    avg_context_recall: Optional[float] = None
    deterministic_pass_rate: float = 1.0
    p95_latency_ms: float = 0.0
    avg_latency_ms: float = 0.0
    component_p95_ms: Dict[str, float] = Field(default_factory=dict)
    total_cost_usd: float = 0.0
    items: List[BaselineItemResult] = Field(default_factory=list)


class RootCauseFinding(BaseModel):
    """Automated root-cause diagnosis explaining a regression or threshold breach."""
    category: str  # retrieval_drop, generation_hallucination, relevancy_drop, deterministic_failure, latency_spike, cost_spike
    severity: str = "critical"  # critical, warning
    metric: str
    baseline_value: Optional[float] = None
    candidate_value: Optional[float] = None
    delta: Optional[float] = None
    affected_cases: List[str] = Field(default_factory=list)
    explanation: str


class RegressionBaselineRequest(BaseModel):
    """Request payload for POST /traceiq/regression/baseline."""
    baseline_name: str = "main"
    project_name: str = "pdf-qna-assistant"
    dataset_path: Optional[str] = None
    cases: Optional[List[GoldenTestCase]] = None
    responses: Optional[List[CandidateItemResponse]] = None
    target_url: Optional[str] = None
    run_ragas: bool = True


class RegressionRunRequest(BaseModel):
    """Request payload for POST /traceiq/regression/run."""
    baseline_name: str = "main"
    project_name: str = "pdf-qna-assistant"
    dataset_path: Optional[str] = None
    cases: Optional[List[GoldenTestCase]] = None
    responses: Optional[List[CandidateItemResponse]] = None
    target_url: Optional[str] = None
    run_ragas: bool = True
    thresholds: Optional[RegressionThresholds] = None


class RegressionRunResult(BaseModel):
    """Complete regression gate outcome with deltas and root-cause diagnostics."""
    run_id: str
    created_at: str = Field(description="UTC ISO timestamp")
    baseline_name: str
    project_name: str = "pdf-qna-assistant"
    passed: bool
    summary_metrics: Dict[str, Any] = Field(default_factory=dict)
    baseline_metrics: Dict[str, Any] = Field(default_factory=dict)
    deltas: Dict[str, Optional[float]] = Field(default_factory=dict)
    thresholds: RegressionThresholds
    root_causes: List[RootCauseFinding] = Field(default_factory=list)
    item_comparisons: List[Dict[str, Any]] = Field(default_factory=list)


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
