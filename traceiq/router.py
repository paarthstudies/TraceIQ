"""
TraceIQ FastAPI Router Module.

Exposes read-only REST endpoints under /traceiq for:
- System and storage health
- Windowed latency metrics (p50/p95/p99 and component breakdown)
- Windowed cost metrics and budget alerts
- Recent traces inspection
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query

from traceiq.evals.engine import get_quality_metrics, run_evaluation_async
from traceiq.metrics import get_cost_metrics, get_latency_metrics
from traceiq.regression.engine import create_baseline_async, run_regression_async
from traceiq.schemas import (
    BaselineSnapshot,
    CostMetricsResponse,
    EvalRecord,
    EvalRunRequest,
    LatencyMetricsResponse,
    QualityMetricsResponse,
    RAGTraceRecord,
    RegressionBaselineRequest,
    RegressionRunRequest,
    RegressionRunResult,
)
from traceiq.storage import get_storage

router = APIRouter(tags=["traceiq"])


@router.get("/health")
async def get_health() -> Dict[str, Any]:
    """Check TraceIQ service and storage health."""
    storage = get_storage()
    total_traces = storage.get_trace_count()
    total_evals = storage.get_eval_count()
    total_regression_runs = storage.get_regression_run_count()
    return {
        "status": "ok",
        "service": "traceiq",
        "version": "0.4.0",
        "storage": "sqlite" if storage.is_sqlite else "postgresql",
        "total_traces": total_traces,
        "total_evals": total_evals,
        "total_regression_runs": total_regression_runs,
    }


@router.get("/metrics/latency", response_model=LatencyMetricsResponse)
async def get_latency(
    window: str = Query(
        default="24h",
        description="Time window for metrics: '1h', '24h', '7d', or 'all'",
    ),
    project_name: Optional[str] = Query(
        default=None, description="Filter metrics by project name"
    ),
    limit_slowest: int = Query(
        default=10, description="Number of top slowest requests to return"
    ),
) -> LatencyMetricsResponse:
    """Retrieve windowed latency percentiles (p50, p95, p99) and component breakdown."""
    return get_latency_metrics(
        window=window, project_name=project_name, limit_slowest=limit_slowest
    )


@router.get("/metrics/cost", response_model=CostMetricsResponse)
async def get_cost(
    window: str = Query(
        default="24h",
        description="Time window for metrics: '1h', '24h', '7d', or 'all'",
    ),
    project_name: Optional[str] = Query(
        default=None, description="Filter metrics by project name"
    ),
    limit_expensive: int = Query(
        default=10, description="Number of most expensive requests to return"
    ),
) -> CostMetricsResponse:
    """Retrieve windowed cost summary, token totals, model breakdown, and budget alerts."""
    return get_cost_metrics(
        window=window, project_name=project_name, limit_expensive=limit_expensive
    )


@router.get("/traces/recent", response_model=List[RAGTraceRecord])
async def get_recent_traces(
    limit: int = Query(default=20, ge=1, le=100, description="Max traces to return"),
    project_name: Optional[str] = Query(
        default=None, description="Filter by project name"
    ),
) -> List[Dict[str, Any]]:
    """Retrieve the most recent traces recorded by TraceIQ."""
    storage = get_storage()
    return storage.get_recent_traces(limit=limit, project_name=project_name)


@router.post("/eval/run", response_model=EvalRecord, status_code=201)
async def run_eval(request: EvalRunRequest) -> EvalRecord:
    """
    Run deterministic checks and/or RAGAS quality evaluations on a stored trace_id
    or inline RAG payload, and persist the evaluation record.
    """
    try:
        return await run_evaluation_async(request)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/metrics/quality", response_model=QualityMetricsResponse)
async def get_quality(
    window: str = Query(
        default="24h",
        description="Time window for quality metrics: '1h', '24h', '7d', or 'all'",
    ),
    project_name: Optional[str] = Query(
        default=None, description="Filter quality metrics by project name"
    ),
    limit_recent: int = Query(
        default=10, ge=1, le=100, description="Number of recent/lowest evals to return"
    ),
) -> QualityMetricsResponse:
    """Retrieve windowed RAG quality metrics (deterministic pass rates + RAGAS averages)."""
    return get_quality_metrics(
        window=window, project_name=project_name, limit_recent=limit_recent
    )


@router.post("/regression/baseline", response_model=BaselineSnapshot, status_code=201)
async def create_regression_baseline(
    request: RegressionBaselineRequest,
) -> BaselineSnapshot:
    """Create and persist a named baseline snapshot from a golden dataset."""
    try:
        return await create_baseline_async(request)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/regression/run", response_model=RegressionRunResult)
async def run_regression_gate(
    request: RegressionRunRequest,
) -> RegressionRunResult:
    """Run regression checks against a named baseline with automated root-cause attribution."""
    try:
        return await run_regression_async(request)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/regression/runs", response_model=List[RegressionRunResult])
async def list_regression_runs(
    limit: int = Query(default=20, ge=1, le=100, description="Max runs to return"),
    baseline_name: Optional[str] = Query(
        default=None, description="Filter runs by baseline name"
    ),
) -> List[Dict[str, Any]]:
    """List recent persisted regression test runs."""
    storage = get_storage()
    return storage.get_regression_runs(limit=limit, baseline_name=baseline_name)
