"""
TraceIQ Evaluation Engine.

Orchestrates deterministic checks and RAGAS semantic evaluations,
persists evaluation records to SQLite, and computes windowed quality metrics.
"""

import asyncio
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional
import uuid

from traceiq.evals.deterministic import run_deterministic_checks
from traceiq.evals.ragas_eval import evaluate_ragas_async
from traceiq.schemas import (
    DeterministicEvalSummary,
    EvalRecord,
    EvalRunRequest,
    QualityMetricsResponse,
    RagasScores,
)
from traceiq.storage import get_storage


async def run_evaluation_async(
    request: EvalRunRequest,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> EvalRecord:
    """
    Execute deterministic and/or RAGAS evaluations for a trace_id or inline payload,
    persist the EvalRecord to storage, and return it.
    """
    t0 = time.perf_counter()
    storage = get_storage()

    query = request.query
    answer = request.answer
    contexts = request.contexts
    project_name = request.project_name

    if request.trace_id:
        trace_row = storage.get_trace_by_id(request.trace_id)
        if trace_row is None and not query:
            raise ValueError(f"Trace '{request.trace_id}' not found in storage.")
        if trace_row is not None:
            if not query:
                query = trace_row.get("query")
            if answer is None:
                answer = trace_row.get("answer")
            if contexts is None:
                contexts = trace_row.get("contexts") or []
            if project_name == "pdf-qna-assistant" and trace_row.get("project_name"):
                project_name = trace_row["project_name"]

    if not query or not query.strip():
        raise ValueError("A non-empty 'query' (or valid 'trace_id') is required to run evaluation.")

    clean_contexts = list(contexts or [])

    # 1. Deterministic checks
    if request.run_deterministic:
        det_summary = run_deterministic_checks(
            answer=answer,
            ground_truth=request.ground_truth,
            require_citations=request.require_citations,
            require_json=request.require_json,
            required_keywords=request.required_keywords,
        )
    else:
        det_summary = DeterministicEvalSummary(passed=True, pass_rate=1.0, checks={})

    # 2. RAGAS semantic evaluations
    if request.run_ragas:
        ragas_scores = await evaluate_ragas_async(
            query=query,
            answer=answer,
            contexts=clean_contexts,
            ground_truth=request.ground_truth,
            llm=llm,
            embeddings=embeddings,
        )
    else:
        ragas_scores = RagasScores(status="skipped")

    eval_latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    record = EvalRecord(
        eval_id=f"eval_{uuid.uuid4().hex[:16]}",
        trace_id=request.trace_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        project_name=project_name,
        query=query,
        answer=answer,
        contexts=clean_contexts,
        ground_truth=request.ground_truth,
        deterministic_passed=det_summary.passed,
        deterministic_pass_rate=det_summary.pass_rate,
        deterministic_checks=det_summary.checks,
        faithfulness=ragas_scores.faithfulness,
        answer_relevancy=ragas_scores.answer_relevancy,
        context_precision=ragas_scores.context_precision,
        context_recall=ragas_scores.context_recall,
        hallucination=ragas_scores.hallucination,
        ragas_status=ragas_scores.status,
        ragas_errors=ragas_scores.errors,
        eval_latency_ms=eval_latency_ms,
    )

    storage.save_eval(record)
    return record


def run_evaluation(
    request: EvalRunRequest,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> EvalRecord:
    """Synchronous wrapper around run_evaluation_async."""
    coro = run_evaluation_async(request=request, llm=llm, embeddings=embeddings)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _avg_or_none(values: List[Optional[float]]) -> Optional[float]:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None
    return round(sum(valid) / len(valid), 4)


def get_quality_metrics(
    window: str = "24h",
    project_name: Optional[str] = None,
    limit_recent: int = 10,
) -> QualityMetricsResponse:
    """Aggregate quality scores, deterministic pass rates, and hallucination stats."""
    storage = get_storage()
    evals = storage.get_evals_in_window(window=window, project_name=project_name)
    total_evals = len(evals)

    if total_evals == 0:
        return QualityMetricsResponse(
            window=window,
            total_evals=0,
            deterministic_pass_rate=0.0,
            check_pass_rates={},
            avg_faithfulness=None,
            avg_answer_relevancy=None,
            avg_context_precision=None,
            avg_context_recall=None,
            avg_hallucination=None,
            hallucination_rate=None,
            lowest_faithfulness_traces=[],
            recent_evals=[],
        )

    det_passed_count = sum(1 for e in evals if e.get("deterministic_passed"))
    det_pass_rate = round(det_passed_count / total_evals, 4)

    # Per-check pass rates (excluding skipped)
    check_stats: Dict[str, List[bool]] = defaultdict(list)
    for e in evals:
        checks = e.get("deterministic_checks") or {}
        for name, info in checks.items():
            if not info.get("skipped", False):
                check_stats[name].append(bool(info.get("passed", False)))

    check_pass_rates = {
        name: round(sum(1 for p in outcomes if p) / len(outcomes), 4)
        for name, outcomes in check_stats.items()
        if outcomes
    }

    avg_faithfulness = _avg_or_none([e.get("faithfulness") for e in evals])
    avg_relevancy = _avg_or_none([e.get("answer_relevancy") for e in evals])
    avg_precision = _avg_or_none([e.get("context_precision") for e in evals])
    avg_recall = _avg_or_none([e.get("context_recall") for e in evals])
    avg_hallucination = _avg_or_none([e.get("hallucination") for e in evals])

    hallucination_scores = [e["hallucination"] for e in evals if e.get("hallucination") is not None]
    hallucination_rate: Optional[float] = None
    if hallucination_scores:
        flagged = sum(1 for h in hallucination_scores if float(h) > 0.5)
        hallucination_rate = round(flagged / len(hallucination_scores), 4)

    with_faithfulness = [e for e in evals if e.get("faithfulness") is not None]
    lowest_faithfulness = sorted(
        with_faithfulness, key=lambda x: float(x["faithfulness"])
    )[:limit_recent]

    lowest_summary = [
        {
            "eval_id": e.get("eval_id"),
            "trace_id": e.get("trace_id"),
            "created_at": e.get("created_at"),
            "query": e.get("query"),
            "faithfulness": e.get("faithfulness"),
            "hallucination": e.get("hallucination"),
            "deterministic_passed": e.get("deterministic_passed"),
        }
        for e in lowest_faithfulness
    ]

    recent_summary = [
        {
            "eval_id": e.get("eval_id"),
            "trace_id": e.get("trace_id"),
            "created_at": e.get("created_at"),
            "query": e.get("query"),
            "deterministic_passed": e.get("deterministic_passed"),
            "faithfulness": e.get("faithfulness"),
            "answer_relevancy": e.get("answer_relevancy"),
            "context_precision": e.get("context_precision"),
            "context_recall": e.get("context_recall"),
            "hallucination": e.get("hallucination"),
            "ragas_status": e.get("ragas_status"),
        }
        for e in evals[:limit_recent]
    ]

    return QualityMetricsResponse(
        window=window,
        total_evals=total_evals,
        deterministic_pass_rate=det_pass_rate,
        check_pass_rates=check_pass_rates,
        avg_faithfulness=avg_faithfulness,
        avg_answer_relevancy=avg_relevancy,
        avg_context_precision=avg_precision,
        avg_context_recall=avg_recall,
        avg_hallucination=avg_hallucination,
        hallucination_rate=hallucination_rate,
        lowest_faithfulness_traces=lowest_summary,
        recent_evals=recent_summary,
    )
