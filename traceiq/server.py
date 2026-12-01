"""
TraceIQ Standalone Observability & Evaluation API Server.

Runs independently (default port 8001) to ingest traces via HTTP, compute costs,
persist telemetry, and serve latency/cost analytics to dashboards or CI gates.

Run from workspace root:
    python -m uvicorn traceiq.server:app --reload --port 8001
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import sys
import uuid

# Ensure workspace root and user site-packages are available regardless of CWD
_this_dir = os.path.dirname(os.path.abspath(__file__))
_workspace_root = os.path.abspath(os.path.join(_this_dir, ".."))
_user_site = os.path.expanduser(r"~\AppData\Roaming\Python\Python310\site-packages")

for _p in [_user_site, _workspace_root]:
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from traceiq.config import get_config
from traceiq.pricing import calculate_request_cost, load_model_pricing
from traceiq.router import router as traceiq_router
from traceiq.schemas import RAGTraceRecord, TraceIngestRequest, TraceIngestResponse
from traceiq.storage import get_storage


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite storage and pricing definitions on server startup."""
    get_config()
    load_model_pricing()
    get_storage()
    yield


app = FastAPI(
    title="TraceIQ Observability & Eval API",
    description="Standalone observability, cost tracking, and evaluation API for RAG systems.",
    version="0.2.0",
    lifespan=lifespan,
)

# Enable CORS for future React frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount read-only analytics and trace query routes
app.include_router(traceiq_router, prefix="/traceiq")


@app.post("/traceiq/traces", response_model=TraceIngestResponse, status_code=201, tags=["traceiq"])
async def ingest_trace(payload: TraceIngestRequest) -> TraceIngestResponse:
    """
    Ingest a completed RAG trace payload, calculate model token/compute costs,
    and persist the enriched telemetry record to storage.
    """
    trace_id = payload.trace_id or f"trace_{uuid.uuid4().hex[:16]}"
    created_at = payload.created_at or datetime.now(timezone.utc).isoformat()

    total_tokens = payload.total_tokens
    if total_tokens is None and (payload.input_tokens is not None or payload.output_tokens is not None):
        total_tokens = (payload.input_tokens or 0) + (payload.output_tokens or 0)

    cost = calculate_request_cost(
        model=payload.model,
        input_tokens=payload.input_tokens,
        output_tokens=payload.output_tokens,
        embedding_tokens=payload.embedding_tokens,
        latency_ms=payload.total_latency_ms,
    )

    record = RAGTraceRecord(
        trace_id=trace_id,
        created_at=created_at,
        project_name=payload.project_name,
        session_id=payload.session_id,
        user_id=payload.user_id,
        query=payload.query,
        retrieval_query=payload.retrieval_query,
        answer=payload.answer,
        contexts=payload.contexts,
        status=payload.status,
        error=payload.error,
        total_latency_ms=payload.total_latency_ms,
        step_latencies=payload.step_latencies,
        input_tokens=payload.input_tokens,
        output_tokens=payload.output_tokens,
        total_tokens=total_tokens,
        input_cost_usd=cost.input_cost_usd,
        output_cost_usd=cost.output_cost_usd,
        total_cost_usd=cost.total_cost_usd,
        model=payload.model,
        sources=payload.sources,
        metadata=payload.metadata,
    )

    storage = get_storage()
    storage.save_trace(record)

    return TraceIngestResponse(
        status="ingested",
        trace_id=trace_id,
        input_cost_usd=cost.input_cost_usd,
        output_cost_usd=cost.output_cost_usd,
        total_cost_usd=cost.total_cost_usd,
        trace=record,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("traceiq.server:app", host="127.0.0.1", port=8001, reload=True)
