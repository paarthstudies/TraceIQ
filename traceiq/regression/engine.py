"""
TraceIQ Regression Engine & Automated Root-Cause Analyzer.

Evaluates candidate RAG outputs (from a live HTTP endpoint or supplied payload),
compares quality, latency, and cost against a named baseline snapshot, enforces
CI/CD thresholds, and attributes failures to retrieval, generation, latency, or cost.
"""

import asyncio
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid

import httpx

from traceiq.evals.deterministic import run_deterministic_checks
from traceiq.evals.ragas_eval import evaluate_ragas_async
from traceiq.metrics import compute_exact_percentiles
from traceiq.pricing import calculate_request_cost
from traceiq.regression.baseline import (
    load_baseline_snapshot,
    load_golden_dataset,
    save_baseline_snapshot,
)
from traceiq.schemas import (
    BaselineItemResult,
    BaselineSnapshot,
    CandidateItemResponse,
    GoldenTestCase,
    RagasScores,
    RegressionBaselineRequest,
    RegressionRunRequest,
    RegressionRunResult,
    RegressionThresholds,
    RootCauseFinding,
)
from traceiq.storage import get_storage


def _avg_or_none(values: List[Optional[float]]) -> Optional[float]:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None
    return round(sum(valid) / len(valid), 4)


async def _query_target_endpoint(
    target_url: str,
    cases: List[GoldenTestCase],
) -> Dict[str, CandidateItemResponse]:
    """Query an external RAG HTTP endpoint (e.g. POST /chat) for each golden test case."""
    endpoint = f"{target_url.rstrip('/')}/chat"
    results: Dict[str, CandidateItemResponse] = {}

    async with httpx.AsyncClient(timeout=30.0) as client:
        for case in cases:
            t0 = time.perf_counter()
            try:
                resp = await client.post(
                    endpoint,
                    json={"question": case.query, "session_id": f"reg_{case.id}"},
                )
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                if resp.status_code >= 400:
                    results[case.id] = CandidateItemResponse(
                        case_id=case.id,
                        query=case.query,
                        total_latency_ms=latency_ms,
                        error=f"HTTP {resp.status_code}: {resp.text[:200]}",
                    )
                    continue

                data = resp.json()
                chunks = data.get("retrieved_chunks") or []
                contexts = [
                    c.get("content", "") if isinstance(c, dict) else str(c)
                    for c in chunks
                ]
                results[case.id] = CandidateItemResponse(
                    case_id=case.id,
                    query=case.query,
                    answer=data.get("answer"),
                    contexts=contexts,
                    total_latency_ms=latency_ms,
                )
            except Exception as exc:
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                results[case.id] = CandidateItemResponse(
                    case_id=case.id,
                    query=case.query,
                    total_latency_ms=latency_ms,
                    error=str(exc),
                )
    return results


async def _resolve_cases_and_responses(
    cases: Optional[List[GoldenTestCase]],
    dataset_path: Optional[str],
    responses: Optional[List[CandidateItemResponse]],
    target_url: Optional[str],
) -> Tuple[List[GoldenTestCase], Dict[str, CandidateItemResponse]]:
    """Resolve golden cases and map each case_id to its candidate response."""
    resolved_cases = cases if cases is not None else load_golden_dataset(dataset_path)
    if not resolved_cases:
        raise ValueError("Golden dataset is empty.")

    if responses is not None:
        resp_map: Dict[str, CandidateItemResponse] = {}
        for idx, r in enumerate(responses):
            key = r.case_id or (resolved_cases[idx].id if idx < len(resolved_cases) else f"case_{idx}")
            resp_map[key] = r
        return resolved_cases, resp_map

    if target_url:
        resp_map = await _query_target_endpoint(target_url, resolved_cases)
        return resolved_cases, resp_map

    raise ValueError("Either 'responses' or 'target_url' must be provided to evaluate.")


async def _evaluate_items(
    cases: List[GoldenTestCase],
    resp_map: Dict[str, CandidateItemResponse],
    run_ragas: bool,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> Tuple[List[BaselineItemResult], Dict[str, List[str]]]:
    """Evaluate all golden cases against their candidate responses."""
    items: List[BaselineItemResult] = []
    det_failures_by_case: Dict[str, List[str]] = {}

    for case in cases:
        resp = resp_map.get(case.id)
        if resp is None:
            resp = CandidateItemResponse(
                case_id=case.id,
                query=case.query,
                error="Missing candidate response",
            )

        # Deterministic evaluation
        det = run_deterministic_checks(
            answer=resp.answer,
            ground_truth=case.ground_truth,
            require_citations=case.require_citations,
            required_keywords=case.required_keywords,
        )
        if not det.passed:
            det_failures_by_case[case.id] = [
                k for k, v in det.checks.items() if not v.skipped and not v.passed
            ]

        # Semantic RAGAS evaluation
        if run_ragas:
            ragas_res = await evaluate_ragas_async(
                query=case.query,
                answer=resp.answer,
                contexts=resp.contexts,
                ground_truth=case.ground_truth,
                llm=llm,
                embeddings=embeddings,
            )
        else:
            ragas_res = RagasScores(status="skipped")

        # Cost calculation
        if resp.cost_usd is not None:
            cost_usd = float(resp.cost_usd)
        else:
            cost_usd = calculate_request_cost(
                model=resp.model,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                latency_ms=resp.total_latency_ms,
            ).total_cost_usd

        items.append(
            BaselineItemResult(
                case_id=case.id,
                query=case.query,
                deterministic_passed=det.passed,
                deterministic_pass_rate=det.pass_rate,
                faithfulness=ragas_res.faithfulness,
                answer_relevancy=ragas_res.answer_relevancy,
                context_precision=ragas_res.context_precision,
                context_recall=ragas_res.context_recall,
                hallucination=ragas_res.hallucination,
                total_latency_ms=round(float(resp.total_latency_ms), 2),
                step_latencies={k: round(float(v), 2) for k, v in resp.step_latencies.items()},
                cost_usd=round(cost_usd, 8),
            )
        )

    return items, det_failures_by_case


def _aggregate_items(items: List[BaselineItemResult]) -> Dict[str, Any]:
    """Compute aggregate quality, exact latency percentiles, and cost over evaluated items."""
    n = len(items)
    if n == 0:
        return {
            "sample_count": 0,
            "avg_faithfulness": None,
            "avg_relevancy": None,
            "avg_context_precision": None,
            "avg_context_recall": None,
            "deterministic_pass_rate": 0.0,
            "p95_latency_ms": 0.0,
            "avg_latency_ms": 0.0,
            "component_p95_ms": {},
            "total_cost_usd": 0.0,
        }

    lat_stats = compute_exact_percentiles([it.total_latency_ms for it in items])

    comp_samples: Dict[str, List[float]] = defaultdict(list)
    for it in items:
        for step, val in it.step_latencies.items():
            comp_samples[step].append(val)

    component_p95 = {
        comp: compute_exact_percentiles(vals).p95
        for comp, vals in comp_samples.items()
    }

    det_pass_rate = round(
        sum(1 for it in items if it.deterministic_passed) / n, 4
    )

    return {
        "sample_count": n,
        "avg_faithfulness": _avg_or_none([it.faithfulness for it in items]),
        "avg_relevancy": _avg_or_none([it.answer_relevancy for it in items]),
        "avg_context_precision": _avg_or_none([it.context_precision for it in items]),
        "avg_context_recall": _avg_or_none([it.context_recall for it in items]),
        "deterministic_pass_rate": det_pass_rate,
        "p95_latency_ms": lat_stats.p95,
        "avg_latency_ms": lat_stats.avg,
        "component_p95_ms": component_p95,
        "total_cost_usd": round(sum(it.cost_usd for it in items), 6),
    }


def diagnose_root_causes(
    baseline: BaselineSnapshot,
    cand_metrics: Dict[str, Any],
    cand_items: List[BaselineItemResult],
    det_failures_by_case: Dict[str, List[str]],
    thresholds: RegressionThresholds,
) -> List[RootCauseFinding]:
    """
    Analyze regressions and threshold breaches, attributing root causes to
    retrieval degradation, generation hallucination, relevancy drop,
    deterministic failures, component latency spikes, or cost spikes.
    """
    findings: List[RootCauseFinding] = []
    base_by_id = {it.case_id: it for it in baseline.items}

    # 1. Retrieval Drop Analysis (context_precision / context_recall)
    retrieval_degraded = False
    base_prec = baseline.avg_context_precision
    cand_prec = cand_metrics.get("avg_context_precision")
    base_rec = baseline.avg_context_recall
    cand_rec = cand_metrics.get("avg_context_recall")

    if base_prec is not None and cand_prec is not None:
        prec_drop = round(base_prec - cand_prec, 4)
        if prec_drop > thresholds.max_quality_drop:
            retrieval_degraded = True
            affected = [
                it.case_id
                for it in cand_items
                if it.context_precision is not None
                and base_by_id.get(it.case_id)
                and base_by_id[it.case_id].context_precision is not None
                and (base_by_id[it.case_id].context_precision - it.context_precision) > thresholds.max_quality_drop
            ]
            findings.append(
                RootCauseFinding(
                    category="retrieval_drop",
                    severity="critical",
                    metric="avg_context_precision",
                    baseline_value=base_prec,
                    candidate_value=cand_prec,
                    delta=round(cand_prec - base_prec, 4),
                    affected_cases=affected or [it.case_id for it in cand_items],
                    explanation=(
                        f"Retrieval precision dropped by {prec_drop:.2f} "
                        f"(baseline {base_prec:.2f} -> candidate {cand_prec:.2f}, max allowed drop {thresholds.max_quality_drop:.2f}). "
                        "Inspect vector index freshness, chunking size, or top-k retriever recall."
                    ),
                )
            )

    if base_rec is not None and cand_rec is not None:
        rec_drop = round(base_rec - cand_rec, 4)
        if rec_drop > thresholds.max_quality_drop:
            retrieval_degraded = True
            affected = [
                it.case_id
                for it in cand_items
                if it.context_recall is not None
                and base_by_id.get(it.case_id)
                and base_by_id[it.case_id].context_recall is not None
                and (base_by_id[it.case_id].context_recall - it.context_recall) > thresholds.max_quality_drop
            ]
            findings.append(
                RootCauseFinding(
                    category="retrieval_drop",
                    severity="critical",
                    metric="avg_context_recall",
                    baseline_value=base_rec,
                    candidate_value=cand_rec,
                    delta=round(cand_rec - base_rec, 4),
                    affected_cases=affected or [it.case_id for it in cand_items],
                    explanation=(
                        f"Retrieval recall dropped by {rec_drop:.2f} "
                        f"(baseline {base_rec:.2f} -> candidate {cand_rec:.2f}). "
                        "Expected evidence is missing from retrieved chunks."
                    ),
                )
            )

    # 2. Generation Hallucination Analysis (faithfulness)
    cand_faith = cand_metrics.get("avg_faithfulness")
    base_faith = baseline.avg_faithfulness
    faith_drop = (
        round(base_faith - cand_faith, 4)
        if (base_faith is not None and cand_faith is not None)
        else 0.0
    )
    faith_below_min = (
        cand_faith is not None
        and thresholds.min_faithfulness is not None
        and cand_faith < thresholds.min_faithfulness
    )
    faith_regressed = faith_drop > thresholds.max_quality_drop

    if faith_below_min or faith_regressed:
        affected = [
            it.case_id
            for it in cand_items
            if it.faithfulness is not None
            and (
                (thresholds.min_faithfulness is not None and it.faithfulness < thresholds.min_faithfulness)
                or (
                    base_by_id.get(it.case_id)
                    and base_by_id[it.case_id].faithfulness is not None
                    and (base_by_id[it.case_id].faithfulness - it.faithfulness) > thresholds.max_quality_drop
                )
            )
        ]
        context_note = (
            "compounded by degraded retrieval contexts"
            if retrieval_degraded
            else "while retrieval context quality remained intact (pure LLM generation hallucination)"
        )
        findings.append(
            RootCauseFinding(
                category="generation_hallucination",
                severity="critical",
                metric="avg_faithfulness",
                baseline_value=base_faith,
                candidate_value=cand_faith,
                delta=round(cand_faith - base_faith, 4) if (base_faith is not None and cand_faith is not None) else None,
                affected_cases=affected,
                explanation=(
                    f"Generation faithfulness is {cand_faith:.2f} "
                    f"(threshold >= {thresholds.min_faithfulness}, baseline {base_faith}), {context_note}. "
                    "Review system prompt grounding constraints or LLM model/temperature changes."
                ),
            )
        )

    # 3. Answer Relevancy Drop
    cand_rel = cand_metrics.get("avg_relevancy")
    base_rel = baseline.avg_relevancy
    rel_drop = (
        round(base_rel - cand_rel, 4)
        if (base_rel is not None and cand_rel is not None)
        else 0.0
    )
    if (
        cand_rel is not None
        and (
            (thresholds.min_relevancy is not None and cand_rel < thresholds.min_relevancy)
            or rel_drop > thresholds.max_quality_drop
        )
    ):
        affected = [
            it.case_id
            for it in cand_items
            if it.answer_relevancy is not None
            and thresholds.min_relevancy is not None
            and it.answer_relevancy < thresholds.min_relevancy
        ]
        findings.append(
            RootCauseFinding(
                category="relevancy_drop",
                severity="critical",
                metric="avg_relevancy",
                baseline_value=base_rel,
                candidate_value=cand_rel,
                delta=round(cand_rel - base_rel, 4) if (base_rel is not None and cand_rel is not None) else None,
                affected_cases=affected,
                explanation=(
                    f"Answer relevancy dropped to {cand_rel:.2f} "
                    f"(threshold >= {thresholds.min_relevancy}, baseline {base_rel})."
                ),
            )
        )

    # 4. Deterministic Rule Failures
    cand_det = cand_metrics.get("deterministic_pass_rate", 1.0)
    if cand_det < thresholds.min_deterministic_pass_rate:
        affected = list(det_failures_by_case.keys())
        failed_rules = sorted({r for rules in det_failures_by_case.values() for r in rules})
        findings.append(
            RootCauseFinding(
                category="deterministic_failure",
                severity="critical",
                metric="deterministic_pass_rate",
                baseline_value=baseline.deterministic_pass_rate,
                candidate_value=cand_det,
                delta=round(cand_det - baseline.deterministic_pass_rate, 4),
                affected_cases=affected,
                explanation=(
                    f"Deterministic pass rate {cand_det:.2%} fell below {thresholds.min_deterministic_pass_rate:.2%}. "
                    f"Failed rule checks: {failed_rules}."
                ),
            )
        )

    # 5. Latency Spike with Component-Level Attribution
    cand_p95 = float(cand_metrics.get("p95_latency_ms", 0.0))
    if thresholds.max_p95_latency_ms is not None and cand_p95 > thresholds.max_p95_latency_ms:
        cand_comp = cand_metrics.get("component_p95_ms") or {}
        base_comp = baseline.component_p95_ms or {}

        # Find component with largest p95 increase
        bottleneck_comp = None
        max_comp_delta = -1.0
        for comp, c_val in cand_comp.items():
            b_val = base_comp.get(comp, 0.0)
            delta = float(c_val) - float(b_val)
            if delta > max_comp_delta:
                max_comp_delta = delta
                bottleneck_comp = comp

        comp_detail = ""
        if bottleneck_comp is not None:
            b_val = base_comp.get(bottleneck_comp, 0.0)
            c_val = cand_comp[bottleneck_comp]
            comp_detail = (
                f" Primary bottleneck: '{bottleneck_comp}' p95 increased by +{max_comp_delta:.1f}ms "
                f"({b_val:.1f}ms -> {c_val:.1f}ms)."
            )

        slow_cases = [
            it.case_id for it in cand_items if it.total_latency_ms > thresholds.max_p95_latency_ms
        ]
        findings.append(
            RootCauseFinding(
                category="latency_spike",
                severity="critical",
                metric="p95_latency_ms",
                baseline_value=baseline.p95_latency_ms,
                candidate_value=cand_p95,
                delta=round(cand_p95 - baseline.p95_latency_ms, 2),
                affected_cases=slow_cases,
                explanation=(
                    f"p95 latency ({cand_p95:.1f}ms) exceeded threshold ({thresholds.max_p95_latency_ms:.1f}ms, "
                    f"baseline {baseline.p95_latency_ms:.1f}ms).{comp_detail}"
                ),
            )
        )

    # 6. Cost Spike Analysis
    cand_cost = float(cand_metrics.get("total_cost_usd", 0.0))
    if thresholds.max_cost_usd is not None and cand_cost > thresholds.max_cost_usd:
        cost_delta = round(cand_cost - baseline.total_cost_usd, 6)
        top_cost_cases = [
            it.case_id
            for it in sorted(cand_items, key=lambda x: x.cost_usd, reverse=True)[:3]
        ]
        findings.append(
            RootCauseFinding(
                category="cost_spike",
                severity="critical",
                metric="total_cost_usd",
                baseline_value=baseline.total_cost_usd,
                candidate_value=cand_cost,
                delta=cost_delta,
                affected_cases=top_cost_cases,
                explanation=(
                    f"Total regression cost (${cand_cost:.6f}) exceeded max_cost_usd (${thresholds.max_cost_usd:.6f}), "
                    f"delta {'+' if cost_delta >= 0 else ''}${cost_delta:.6f} vs baseline (${baseline.total_cost_usd:.6f}). "
                    "Check prompt/context token bloat or higher-tier model routing."
                ),
            )
        )

    return findings


async def create_baseline_async(
    request: RegressionBaselineRequest,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> BaselineSnapshot:
    """Evaluate a golden dataset and persist a named BaselineSnapshot."""
    cases, resp_map = await _resolve_cases_and_responses(
        cases=request.cases,
        dataset_path=request.dataset_path,
        responses=request.responses,
        target_url=request.target_url,
    )
    items, _ = await _evaluate_items(
        cases=cases,
        resp_map=resp_map,
        run_ragas=request.run_ragas,
        llm=llm,
        embeddings=embeddings,
    )
    agg = _aggregate_items(items)

    snapshot = BaselineSnapshot(
        baseline_name=request.baseline_name,
        created_at=datetime.now(timezone.utc).isoformat(),
        project_name=request.project_name,
        dataset_path=request.dataset_path,
        sample_count=agg["sample_count"],
        avg_faithfulness=agg["avg_faithfulness"],
        avg_relevancy=agg["avg_relevancy"],
        avg_context_precision=agg["avg_context_precision"],
        avg_context_recall=agg["avg_context_recall"],
        deterministic_pass_rate=agg["deterministic_pass_rate"],
        p95_latency_ms=agg["p95_latency_ms"],
        avg_latency_ms=agg["avg_latency_ms"],
        component_p95_ms=agg["component_p95_ms"],
        total_cost_usd=agg["total_cost_usd"],
        items=items,
    )
    return save_baseline_snapshot(snapshot)


async def run_regression_async(
    request: RegressionRunRequest,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> RegressionRunResult:
    """Run candidate regression evaluation against a named baseline and diagnose root causes."""
    baseline = load_baseline_snapshot(request.baseline_name)
    if baseline is None:
        raise ValueError(f"Baseline '{request.baseline_name}' not found. Create it first via POST /traceiq/regression/baseline.")

    thresholds = request.thresholds or RegressionThresholds()

    cases, resp_map = await _resolve_cases_and_responses(
        cases=request.cases,
        dataset_path=request.dataset_path or baseline.dataset_path,
        responses=request.responses,
        target_url=request.target_url,
    )
    cand_items, det_failures = await _evaluate_items(
        cases=cases,
        resp_map=resp_map,
        run_ragas=request.run_ragas,
        llm=llm,
        embeddings=embeddings,
    )
    cand_metrics = _aggregate_items(cand_items)

    root_causes = diagnose_root_causes(
        baseline=baseline,
        cand_metrics=cand_metrics,
        cand_items=cand_items,
        det_failures_by_case=det_failures,
        thresholds=thresholds,
    )
    passed = len(root_causes) == 0

    baseline_metrics = {
        "sample_count": baseline.sample_count,
        "avg_faithfulness": baseline.avg_faithfulness,
        "avg_relevancy": baseline.avg_relevancy,
        "avg_context_precision": baseline.avg_context_precision,
        "avg_context_recall": baseline.avg_context_recall,
        "deterministic_pass_rate": baseline.deterministic_pass_rate,
        "p95_latency_ms": baseline.p95_latency_ms,
        "avg_latency_ms": baseline.avg_latency_ms,
        "component_p95_ms": baseline.component_p95_ms,
        "total_cost_usd": baseline.total_cost_usd,
    }

    def _delta(key: str) -> Optional[float]:
        b = baseline_metrics.get(key)
        c = cand_metrics.get(key)
        if b is None or c is None:
            return None
        return round(float(c) - float(b), 4)

    deltas = {
        "avg_faithfulness": _delta("avg_faithfulness"),
        "avg_relevancy": _delta("avg_relevancy"),
        "avg_context_precision": _delta("avg_context_precision"),
        "avg_context_recall": _delta("avg_context_recall"),
        "deterministic_pass_rate": _delta("deterministic_pass_rate"),
        "p95_latency_ms": _delta("p95_latency_ms"),
        "total_cost_usd": _delta("total_cost_usd"),
    }

    base_by_id = {it.case_id: it for it in baseline.items}
    item_comparisons = []
    for it in cand_items:
        b_item = base_by_id.get(it.case_id)
        item_comparisons.append(
            {
                "case_id": it.case_id,
                "query": it.query,
                "deterministic_passed": it.deterministic_passed,
                "faithfulness": it.faithfulness,
                "baseline_faithfulness": b_item.faithfulness if b_item else None,
                "answer_relevancy": it.answer_relevancy,
                "context_precision": it.context_precision,
                "total_latency_ms": it.total_latency_ms,
                "baseline_latency_ms": b_item.total_latency_ms if b_item else None,
                "cost_usd": it.cost_usd,
            }
        )

    result = RegressionRunResult(
        run_id=f"reg_{uuid.uuid4().hex[:16]}",
        created_at=datetime.now(timezone.utc).isoformat(),
        baseline_name=request.baseline_name,
        project_name=request.project_name,
        passed=passed,
        summary_metrics=cand_metrics,
        baseline_metrics=baseline_metrics,
        deltas=deltas,
        thresholds=thresholds,
        root_causes=root_causes,
        item_comparisons=item_comparisons,
    )

    get_storage().save_regression_run(result)
    return result


def run_regression(
    request: RegressionRunRequest,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> RegressionRunResult:
    """Synchronous wrapper around run_regression_async."""
    coro = run_regression_async(request=request, llm=llm, embeddings=embeddings)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()
