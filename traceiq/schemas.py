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
    trace_id: Optional[str] = None
    name: str = "rag-request"
    user_id: Optional[str] = None
    session_id: Optional[str] = None
    query: str
    retrieval_query: str
    answer: Optional[str] = None
    error: Optional[str] = None
    total_latency_ms: float = 0.0
    retrieval_latency_ms: float = 0.0
    generation_latency_ms: float = 0.0
    chunk_count: int = 0
    token_usage: Optional[TokenUsage] = None
    model: Optional[str] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
