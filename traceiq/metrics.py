"""
TraceIQ Metrics & Analytics Engine.

Calculates windowed latency percentiles (p50, p95, p99, avg, min, max) over raw samples,
component-level latency breakdowns, token consumption, cost aggregations, and budget alerts.
"""

from collections import defaultdict
from datetime import datetime, timezone
import os
from typing import Any, Dict, List, Optional

from traceiq.config import get_config
from traceiq.schemas import (
    CostMetricsResponse,
    DailyCostPoint,
    LatencyMetricsResponse,
    LatencyPercentiles,
)
from traceiq.storage import get_storage


def compute_exact_percentiles(raw_samples: List[float]) -> LatencyPercentiles:
    """
    Compute exact percentiles (p50, p95, p99), average, min, max, and count.
    Uses standard linear interpolation over raw samples in the window.
    Never averages pre-computed percentiles.
    """
    valid = [float(x) for x in raw_samples if x is not None and x >= 0]
    n = len(valid)

    if n == 0:
        return LatencyPercentiles(
            p50=0.0, p95=0.0, p99=0.0, avg=0.0, min=0.0, max=0.0, sample_count=0
        )

    sorted_vals = sorted(valid)

    if n == 1:
        val = round(sorted_vals[0], 2)
        return LatencyPercentiles(
            p50=val, p95=val, p99=val, avg=val, min=val, max=val, sample_count=1
        )

    def _calc_p(p: float) -> float:
        # p is in [0, 100]
        rank = (p / 100.0) * (n - 1)
        lower = int(rank)
        upper = min(lower + 1, n - 1)
        weight = rank - lower
        val = sorted_vals[lower] * (1.0 - weight) + sorted_vals[upper] * weight
        return round(val, 2)

    return LatencyPercentiles(
        p50=_calc_p(50.0),
        p95=_calc_p(95.0),
        p99=_calc_p(99.0),
        avg=round(sum(sorted_vals) / n, 2),
        min=round(sorted_vals[0], 2),
        max=round(sorted_vals[-1], 2),
        sample_count=n,
    )


def get_latency_metrics(
    window: str = "24h",
    project_name: Optional[str] = None,
    limit_slowest: int = 10,
) -> LatencyMetricsResponse:
    """
    Compute latency metrics for overall requests and individual components
    (e.g., retrieval, llm-generation) across the given window.
    """
    storage = get_storage()
    traces = storage.get_traces_in_window(window=window, project_name=project_name)

    # 1. Overall latencies
    overall_samples = [
        t["total_latency_ms"] for t in traces if t.get("total_latency_ms") is not None
    ]
    overall_percentiles = compute_exact_percentiles(overall_samples)

    # 2. Component-level breakdown
    component_samples: Dict[str, List[float]] = defaultdict(list)
    for t in traces:
        steps = t.get("step_latencies") or {}
        for step_name, latency in steps.items():
            if latency is not None:
                component_samples[str(step_name)].append(float(latency))

    by_component: Dict[str, LatencyPercentiles] = {}
    for comp_name, samples in component_samples.items():
        by_component[comp_name] = compute_exact_percentiles(samples)

    # 3. Top slowest requests
    sorted_slowest = sorted(
        traces, key=lambda x: x.get("total_latency_ms", 0.0), reverse=True
    )[:limit_slowest]

    top_slowest = [
        {
            "trace_id": t.get("trace_id"),
            "created_at": t.get("created_at"),
            "query": t.get("query"),
            "model": t.get("model"),
            "status": t.get("status"),
            "total_latency_ms": t.get("total_latency_ms"),
            "step_latencies": t.get("step_latencies"),
        }
        for t in sorted_slowest
    ]

    return LatencyMetricsResponse(
        window=window,
        sample_count=len(overall_samples),
        overall=overall_percentiles,
        by_component=by_component,
        top_slowest=top_slowest,
    )


def get_cost_metrics(
    window: str = "24h",
    project_name: Optional[str] = None,
    limit_expensive: int = 10,
) -> CostMetricsResponse:
    """
    Compute cost and token analytics, model breakdowns, daily trends,
    and check budget threshold alerts for the specified window.
    """
    storage = get_storage()
    traces = storage.get_traces_in_window(window=window, project_name=project_name)

    total_requests = len(traces)
    total_cost_usd = 0.0
    total_input_tokens = 0
    total_output_tokens = 0
    total_tokens = 0

    cost_by_model: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "cost_usd": 0.0,
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "avg_cost_per_request": 0.0,
        }
    )

    cost_by_session: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"cost_usd": 0.0, "requests": 0, "total_tokens": 0}
    )

    daily_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"cost_usd": 0.0, "requests": 0, "total_tokens": 0}
    )

    for t in traces:
        c_usd = float(t.get("total_cost_usd") or 0.0)
        inp = int(t.get("input_tokens") or 0)
        out = int(t.get("output_tokens") or 0)
        tot = int(t.get("total_tokens") or (inp + out))

        total_cost_usd += c_usd
        total_input_tokens += inp
        total_output_tokens += out
        total_tokens += tot

        # By model
        model_name = t.get("model") or "unknown"
        m_entry = cost_by_model[model_name]
        m_entry["cost_usd"] += c_usd
        m_entry["requests"] += 1
        m_entry["input_tokens"] += inp
        m_entry["output_tokens"] += out
        m_entry["total_tokens"] += tot

        # By session
        session_id = t.get("session_id")
        if session_id:
            s_entry = cost_by_session[session_id]
            s_entry["cost_usd"] += c_usd
            s_entry["requests"] += 1
            s_entry["total_tokens"] += tot

        # Daily trend
        created_at_str = t.get("created_at") or ""
        day_key = created_at_str[:10] if len(created_at_str) >= 10 else datetime.now(timezone.utc).strftime("%Y-%m-%d")
        d_entry = daily_map[day_key]
        d_entry["cost_usd"] += c_usd
        d_entry["requests"] += 1
        d_entry["total_tokens"] += tot

    # Finalize model averages and rounding
    for m_entry in cost_by_model.values():
        m_entry["cost_usd"] = round(m_entry["cost_usd"], 6)
        if m_entry["requests"] > 0:
            m_entry["avg_cost_per_request"] = round(
                m_entry["cost_usd"] / m_entry["requests"], 6
            )

    for s_entry in cost_by_session.values():
        s_entry["cost_usd"] = round(s_entry["cost_usd"], 6)

    # Format daily trend sorted by date
    daily_cost_trend = [
        DailyCostPoint(
            date=day,
            cost_usd=round(info["cost_usd"], 6),
            requests=info["requests"],
            total_tokens=info["total_tokens"],
        )
        for day, info in sorted(daily_map.items())
    ]

    # Most expensive requests
    sorted_expensive = sorted(
        traces, key=lambda x: x.get("total_cost_usd", 0.0), reverse=True
    )[:limit_expensive]

    most_expensive_requests = [
        {
            "trace_id": t.get("trace_id"),
            "created_at": t.get("created_at"),
            "query": t.get("query"),
            "model": t.get("model"),
            "total_cost_usd": round(float(t.get("total_cost_usd") or 0.0), 6),
            "total_tokens": t.get("total_tokens") or 0,
            "total_latency_ms": t.get("total_latency_ms") or 0.0,
        }
        for t in sorted_expensive
    ]

    avg_cost = round(total_cost_usd / total_requests, 6) if total_requests > 0 else 0.0

    # Daily budget threshold evaluation
    daily_budget_usd = float(os.getenv("TRACEIQ_DAILY_BUDGET_USD", "10.0"))
    # Compute spend in current UTC day
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    current_daily_spend_usd = round(daily_map.get(today_str, {}).get("cost_usd", 0.0), 6)
    budget_alert = bool(current_daily_spend_usd >= daily_budget_usd)

    return CostMetricsResponse(
        window=window,
        total_requests=total_requests,
        total_cost_usd=round(total_cost_usd, 6),
        avg_cost_per_request=avg_cost,
        total_input_tokens=total_input_tokens,
        total_output_tokens=total_output_tokens,
        total_tokens=total_tokens,
        cost_by_model=dict(cost_by_model),
        cost_by_session=dict(cost_by_session),
        daily_cost_trend=daily_cost_trend,
        most_expensive_requests=most_expensive_requests,
        daily_budget_usd=daily_budget_usd,
        current_daily_spend_usd=current_daily_spend_usd,
        budget_alert=budget_alert,
    )
