#!/usr/bin/env python
"""
TraceIQ Phase 2 Verification Script: Latency Monitoring & Cost-per-Request Tracking.

Verifies:
1. Configurable model pricing engine & token cost math (Gemini, OpenAI, Ollama, None edge cases).
2. Exact windowed percentiles (p50, p95, p99) computed from raw samples without averaging.
3. Component-level latency breakdown (retrieval vs llm-generation).
4. SQLite telemetry persistence and automatic trace hook in trace_rag_request.
5. FastAPI /traceiq REST endpoints (/health, /metrics/latency, /metrics/cost, /traces/recent).
"""

from datetime import datetime, timezone
import math
import os
import sys
import time
from unittest.mock import MagicMock

# Bootstrap paths
_script_dir = os.path.dirname(os.path.abspath(__file__))
_workspace_root = os.path.abspath(os.path.join(_script_dir, ".."))
_backend_dir = os.path.join(_workspace_root, "PDF qna Assistant", "backend")

# Ensure user site-packages are discovered on environments with strict AppLocker/WDAC policies
_user_site = os.path.expanduser(r"~\AppData\Roaming\Python\Python310\site-packages")
if os.path.isdir(_user_site) and _user_site not in sys.path:
    sys.path.insert(0, _user_site)

for _p in [_workspace_root, _backend_dir]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Avoid torch/unsloth AppData policy block in sandbox
if "sentence_transformers" not in sys.modules:
    sys.modules["sentence_transformers"] = None  # type: ignore

# Ensure uuid_utils exports required integer hooks if a custom/stub version is present
try:
    import uuid_utils
    if not hasattr(uuid_utils, "_uuid4_int"):
        import uuid as _std_uuid
        uuid_utils._uuid4_int = lambda: _std_uuid.uuid4().int
    if not hasattr(uuid_utils, "_uuid7_int"):
        import time as _time
        def _u7_int(ts=None, nanos=None):
            ms = int(_time.time() * 1000) if ts is None else int(ts * 1000)
            rand_a = int.from_bytes(os.urandom(2), "big") & 0x0FFF
            rand_b = int.from_bytes(os.urandom(8), "big") & 0x3FFFFFFFFFFFFFFF
            return ((ms & 0xFFFFFFFFFFFF) << 80) | (0x7 << 76) | (rand_a << 64) | (0x2 << 62) | rand_b
        uuid_utils._uuid7_int = _u7_int
except Exception:
    pass

from traceiq.metrics import (
    compute_exact_percentiles,
    get_cost_metrics,
    get_latency_metrics,
)
from traceiq.pricing import calculate_request_cost, get_model_rates, load_model_pricing
from traceiq.schemas import RAGTraceRecord
from traceiq.storage import get_storage
from traceiq.tracing import (
    trace_generation,
    trace_rag_request,
    trace_retrieval,
)


def test_pricing_engine() -> bool:
    print("=" * 65)
    print("STEP 1: Testing Model Pricing Engine & Edge Cases")
    print("=" * 65)

    load_model_pricing()

    # 1. Gemini 3 Flash Preview: input $0.15/1M, output $0.60/1M
    cost_gemini = calculate_request_cost(
        model="gemini-3-flash-preview", input_tokens=2_000, output_tokens=500
    )
    expected_input = (2_000 / 1_000_000) * 0.15  # 0.000300
    expected_output = (500 / 1_000_000) * 0.60   # 0.000300
    expected_total = expected_input + expected_output  # 0.000600

    assert math.isclose(cost_gemini.input_cost_usd, expected_input, rel_tol=1e-5), f"Gemini input mismatch: {cost_gemini.input_cost_usd}"
    assert math.isclose(cost_gemini.output_cost_usd, expected_output, rel_tol=1e-5), f"Gemini output mismatch: {cost_gemini.output_cost_usd}"
    assert math.isclose(cost_gemini.total_cost_usd, expected_total, rel_tol=1e-5), f"Gemini total mismatch: {cost_gemini.total_cost_usd}"
    print(f"  [+] Gemini 3 Flash math verified: 2k in + 500 out -> ${cost_gemini.total_cost_usd:.6f}")

    # 2. OpenAI GPT-4o: input $2.50/1M, output $10.00/1M
    cost_gpt4o = calculate_request_cost(
        model="gpt-4o", input_tokens=10_000, output_tokens=2_000
    )
    exp_gpt_total = (10_000 / 1_000_000 * 2.50) + (2_000 / 1_000_000 * 10.00)
    assert math.isclose(cost_gpt4o.total_cost_usd, exp_gpt_total, rel_tol=1e-5), f"GPT-4o mismatch: {cost_gpt4o.total_cost_usd}"
    print(f"  [+] GPT-4o math verified: 10k in + 2k out -> ${cost_gpt4o.total_cost_usd:.6f}")

    # 3. Ollama local compute TCO: $0.00 API cost + $0.0002/sec
    cost_ollama = calculate_request_cost(
        model="ollama/llama3", input_tokens=5_000, output_tokens=1_000, latency_ms=2_500.0
    )
    exp_compute = (2500.0 / 1000.0) * 0.0002  # 0.0005
    assert math.isclose(cost_ollama.input_cost_usd, 0.0), "Ollama input cost should be 0.0"
    assert math.isclose(cost_ollama.compute_cost_usd, exp_compute, rel_tol=1e-5), f"Ollama compute cost mismatch: {cost_ollama.compute_cost_usd}"
    assert math.isclose(cost_ollama.total_cost_usd, exp_compute, rel_tol=1e-5), f"Ollama total mismatch: {cost_ollama.total_cost_usd}"
    print(f"  [+] Ollama compute TCO verified: 2.5s execution -> ${cost_ollama.total_cost_usd:.6f}")

    # 4. Edge Cases: None tokens, None model, zero tokens
    cost_none = calculate_request_cost(model=None, input_tokens=None, output_tokens=None)
    assert cost_none.total_cost_usd == 0.0, "None tokens should yield 0.0 total cost"
    assert cost_none.input_cost_usd == 0.0
    print("  [+] Edge case verified: None tokens & None model handled safely without crashing")
    print()
    return True


def test_percentile_math() -> bool:
    print("=" * 65)
    print("STEP 2: Testing Exact Percentiles Math (Raw Samples)")
    print("=" * 65)

    # Known distribution: integers 1 to 100
    raw_samples = [float(i) for i in range(1, 101)]
    p = compute_exact_percentiles(raw_samples)

    # For N=100 from 1 to 100:
    # rank p50 = 0.50 * 99 = 49.5 -> 50 + 0.5 * 1 = 50.5
    # rank p95 = 0.95 * 99 = 94.05 -> 95 + 0.05 * 1 = 95.05
    # rank p99 = 0.99 * 99 = 98.01 -> 99 + 0.01 * 1 = 99.01
    assert math.isclose(p.p50, 50.5, rel_tol=1e-3), f"p50 mismatch: got {p.p50}, expected 50.5"
    assert math.isclose(p.p95, 95.05, rel_tol=1e-3), f"p95 mismatch: got {p.p95}, expected 95.05"
    assert math.isclose(p.p99, 99.01, rel_tol=1e-3), f"p99 mismatch: got {p.p99}, expected 99.01"
    assert math.isclose(p.avg, 50.5, rel_tol=1e-3), f"avg mismatch: got {p.avg}, expected 50.5"
    assert math.isclose(p.min, 1.0), f"min mismatch: got {p.min}"
    assert math.isclose(p.max, 100.0), f"max mismatch: got {p.max}"
    assert p.sample_count == 100

    print(f"  [+] Exact percentile math verified on 100 raw samples:")
    print(f"      min={p.min}ms, p50={p.p50}ms, avg={p.avg}ms, p95={p.p95}ms, p99={p.p99}ms, max={p.max}ms")

    # Single-sample edge case
    p_single = compute_exact_percentiles([42.0])
    assert p_single.p50 == 42.0 and p_single.p95 == 42.0 and p_single.sample_count == 1
    print("  [+] Edge case verified: Single-sample percentiles are exact")

    # Empty-sample edge case
    p_empty = compute_exact_percentiles([])
    assert p_empty.sample_count == 0 and p_empty.p50 == 0.0
    print("  [+] Edge case verified: Empty-sample percentiles return 0.0 safely")
    print()
    return True


def test_telemetry_seeding_and_metrics() -> bool:
    print("=" * 65)
    print("STEP 3: Seeding Realistic Telemetry & Verifying Storage")
    print("=" * 65)

    storage = get_storage()
    storage.clear_all()

    # Seed 30 synthetic traces across different models and latencies
    models = ["gemini-3-flash-preview", "gemini-2.5-pro", "gpt-4o-mini"]
    now_iso = datetime.now(timezone.utc).isoformat()

    for i in range(1, 31):
        chosen_model = models[i % len(models)]
        inp_tok = 500 + i * 50
        out_tok = 100 + i * 20
        ret_ms = round(20.0 + (i * 2.5), 2)
        gen_ms = round(150.0 + (i * 12.0), 2)
        tot_ms = round(ret_ms + gen_ms + 10.0, 2)

        cost = calculate_request_cost(chosen_model, input_tokens=inp_tok, output_tokens=out_tok)

        rec = RAGTraceRecord(
            trace_id=f"test_trace_{i:03d}",
            created_at=now_iso,
            project_name="pdf-qna-assistant",
            session_id=f"session_{i % 3}",
            user_id=f"user_{i % 5}",
            query=f"Test question #{i} on distributed consensus",
            retrieval_query=f"distributed consensus question {i}",
            answer=f"Synthesized answer #{i}",
            status="error" if i == 13 else "success",
            error="Simulated network timeout" if i == 13 else None,
            total_latency_ms=tot_ms,
            step_latencies={"retrieval": ret_ms, "llm-generation": gen_ms},
            input_tokens=inp_tok,
            output_tokens=out_tok,
            total_tokens=inp_tok + out_tok,
            input_cost_usd=cost.input_cost_usd,
            output_cost_usd=cost.output_cost_usd,
            total_cost_usd=cost.total_cost_usd,
            model=chosen_model,
        )
        storage.save_trace(rec)

    total_in_db = storage.get_trace_count()
    assert total_in_db == 30, f"Expected 30 traces in DB, found {total_in_db}"
    print(f"  [+] Successfully seeded and verified {total_in_db} traces in SQLite storage")

    # Verify Latency Metrics aggregation
    lat_metrics = get_latency_metrics(window="24h")
    assert lat_metrics.sample_count == 30
    assert "retrieval" in lat_metrics.by_component
    assert "llm-generation" in lat_metrics.by_component
    assert len(lat_metrics.top_slowest) == 10
    print(f"  [+] Latency metrics aggregated:")
    print(f"      Overall p50={lat_metrics.overall.p50}ms, p95={lat_metrics.overall.p95}ms, p99={lat_metrics.overall.p99}ms")
    print(f"      Retrieval p50={lat_metrics.by_component['retrieval'].p50}ms")
    print(f"      LLM Generation p50={lat_metrics.by_component['llm-generation'].p50}ms")

    # Verify Cost Metrics aggregation
    cost_metrics = get_cost_metrics(window="24h")
    assert cost_metrics.total_requests == 30
    assert cost_metrics.total_cost_usd > 0.0
    assert cost_metrics.total_tokens > 0
    assert "gemini-3-flash-preview" in cost_metrics.cost_by_model
    assert len(cost_metrics.cost_by_session) == 3
    print(f"  [+] Cost metrics aggregated:")
    print(f"      Total Requests={cost_metrics.total_requests}, Total Cost=${cost_metrics.total_cost_usd:.6f}")
    print(f"      Avg Cost/Req=${cost_metrics.avg_cost_per_request:.6f}, Total Tokens={cost_metrics.total_tokens}")
    print(f"      Budget Alert={cost_metrics.budget_alert} (Daily spend: ${cost_metrics.current_daily_spend_usd:.4f} / Budget: ${cost_metrics.daily_budget_usd:.2f})")
    print()
    return True


def test_live_tracing_auto_hook() -> bool:
    print("=" * 65)
    print("STEP 4: Testing Live Tracing Engine Auto-Persistence & Cost Hook")
    print("=" * 65)

    storage = get_storage()
    count_before = storage.get_trace_count()

    # Execute a simulated RAG trace using traceiq context managers
    query_text = "What is Raft consensus algorithm?"
    with trace_rag_request(
        query=query_text,
        session_id="session_live_test",
        user_id="user_live_test",
    ) as root:
        with trace_retrieval(query=query_text) as ret:
            time.sleep(0.02)
            ret.update(
                output={"chunk_count": 3},
                metadata={"latency_ms": 22.5, "sources": [{"file": "raft.pdf", "page": 1}]},
            )

        with trace_generation(question=query_text, model="gemini-3-flash-preview") as gen:
            time.sleep(0.03)
            gen.update(
                output="Raft is a consensus algorithm designed for understandability.",
                model="gemini-3-flash-preview",
                usage_details={"input": 1200, "output": 250, "total": 1450},
                metadata={"latency_ms": 310.2},
            )

        root.update(output={"answer": "Raft is a consensus algorithm designed for understandability."})

    count_after = storage.get_trace_count()
    assert count_after == count_before + 1, f"Expected count to increase by 1 (before={count_before}, after={count_after})"

    recent = storage.get_recent_traces(limit=1)[0]
    assert recent["query"] == query_text
    assert recent["model"] == "gemini-3-flash-preview"
    assert recent["input_tokens"] == 1200
    assert recent["output_tokens"] == 250
    assert recent["total_cost_usd"] > 0.0
    assert "retrieval" in recent["step_latencies"]
    assert "llm-generation" in recent["step_latencies"]

    print("  [+] Automatic trace persistence verified:")
    print(f"      Trace ID={recent['trace_id']}")
    print(f"      Step Latencies={recent['step_latencies']}")
    print(f"      Tokens: input={recent['input_tokens']}, output={recent['output_tokens']}, cost=${recent['total_cost_usd']:.6f}")
    print()
    return True


def test_fastapi_endpoints() -> bool:
    print("=" * 65)
    print("STEP 5: Testing FastAPI /traceiq Router Endpoints")
    print("=" * 65)

    from starlette.testclient import TestClient
    import main as app_module

    client = TestClient(app_module.app)

    # 1. Health endpoint
    res_health = client.get("/traceiq/health")
    assert res_health.status_code == 200, f"Health check failed: {res_health.text}"
    health_data = res_health.json()
    assert health_data["status"] == "ok"
    assert health_data["service"] == "traceiq"
    assert health_data["version"] == "0.2.0"
    assert health_data["storage"] == "sqlite"
    assert health_data["total_traces"] > 0
    print(f"  [+] GET /traceiq/health -> 200 OK: {health_data}")

    # 2. Latency metrics endpoint
    res_lat = client.get("/traceiq/metrics/latency?window=24h")
    assert res_lat.status_code == 200, f"Latency metrics failed: {res_lat.text}"
    lat_data = res_lat.json()
    assert "overall" in lat_data
    assert "by_component" in lat_data
    assert "top_slowest" in lat_data
    print(f"  [+] GET /traceiq/metrics/latency?window=24h -> 200 OK (overall p50={lat_data['overall']['p50']}ms)")

    # 3. Cost metrics endpoint
    res_cost = client.get("/traceiq/metrics/cost?window=24h")
    assert res_cost.status_code == 200, f"Cost metrics failed: {res_cost.text}"
    cost_data = res_cost.json()
    assert "total_cost_usd" in cost_data
    assert "cost_by_model" in cost_data
    assert "daily_cost_trend" in cost_data
    assert "budget_alert" in cost_data
    print(f"  [+] GET /traceiq/metrics/cost?window=24h -> 200 OK (total_cost=${cost_data['total_cost_usd']:.6f}, budget_alert={cost_data['budget_alert']})")

    # 4. Recent traces endpoint
    res_traces = client.get("/traceiq/traces/recent?limit=5")
    assert res_traces.status_code == 200, f"Recent traces failed: {res_traces.text}"
    traces_data = res_traces.json()
    assert isinstance(traces_data, list)
    assert len(traces_data) <= 5
    print(f"  [+] GET /traceiq/traces/recent?limit=5 -> 200 OK (returned {len(traces_data)} traces)")

    print()
    return True


def main():
    print("\n" + "=" * 65)
    print("TraceIQ Phase 2 - Latency Monitoring & Cost Tracking Verification")
    print("=" * 65 + "\n")

    test_pricing_engine()
    test_percentile_math()
    test_telemetry_seeding_and_metrics()
    test_live_tracing_auto_hook()
    test_fastapi_endpoints()

    print("=" * 65)
    print("ALL PHASE 2 VERIFICATIONS PASSED SUCCESSFULLY!")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
