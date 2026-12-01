#!/usr/bin/env python
"""
TraceIQ Phase 2 Verification Script (Standalone Service Architecture).

Verifies:
1. Configurable model pricing engine & token cost math (Gemini, OpenAI, Ollama, None edge cases).
2. Exact windowed percentiles (p50, p95, p99) computed from raw samples without averaging.
3. Standalone TraceIQ FastAPI server (`traceiq/server.py`):
   - POST /traceiq/traces ingestion + cost calculation + SQLite persistence
   - GET /traceiq/health, /traceiq/metrics/latency, /traceiq/metrics/cost, /traceiq/traces/recent
4. Non-blocking HTTP telemetry exporter in `traceiq/tracing.py`:
   - Safe fallback when TraceIQ server is unreachable
   - End-to-end HTTP export to POST /traceiq/traces
5. Decoupled PDF Q&A RAG app (`PDF qna Assistant/backend/main.py`):
   - /traceiq/* routes are NOT exposed on the RAG Swagger UI (/upload and /chat only).
"""

from datetime import datetime, timezone
import math
import os
import sys
import time
from unittest.mock import patch

import httpx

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

from starlette.testclient import TestClient

from traceiq.metrics import compute_exact_percentiles
from traceiq.pricing import calculate_request_cost, load_model_pricing
from traceiq.server import app as traceiq_app
from traceiq.storage import get_storage
from traceiq.tracing import (
    flush_traces,
    trace_generation,
    trace_rag_request,
    trace_retrieval,
)


class _MockDoc:
    def __init__(self, page_content: str) -> None:
        self.page_content = page_content
        self.metadata = {"source": "raft.pdf", "page": 0}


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

    assert math.isclose(cost_gemini.input_cost_usd, expected_input, rel_tol=1e-5)
    assert math.isclose(cost_gemini.output_cost_usd, expected_output, rel_tol=1e-5)
    assert math.isclose(cost_gemini.total_cost_usd, expected_total, rel_tol=1e-5)
    print(f"  [+] Gemini 3 Flash math verified: 2k in + 500 out -> ${cost_gemini.total_cost_usd:.6f}")

    # 2. OpenAI GPT-4o: input $2.50/1M, output $10.00/1M
    cost_gpt4o = calculate_request_cost(
        model="gpt-4o", input_tokens=10_000, output_tokens=2_000
    )
    exp_gpt_total = (10_000 / 1_000_000 * 2.50) + (2_000 / 1_000_000 * 10.00)
    assert math.isclose(cost_gpt4o.total_cost_usd, exp_gpt_total, rel_tol=1e-5)
    print(f"  [+] GPT-4o math verified: 10k in + 2k out -> ${cost_gpt4o.total_cost_usd:.6f}")

    # 3. Ollama local compute TCO: $0.00 API cost + $0.0002/sec
    cost_ollama = calculate_request_cost(
        model="ollama/llama3", input_tokens=5_000, output_tokens=1_000, latency_ms=2_500.0
    )
    exp_compute = (2500.0 / 1000.0) * 0.0002  # 0.0005
    assert math.isclose(cost_ollama.input_cost_usd, 0.0)
    assert math.isclose(cost_ollama.compute_cost_usd, exp_compute, rel_tol=1e-5)
    assert math.isclose(cost_ollama.total_cost_usd, exp_compute, rel_tol=1e-5)
    print(f"  [+] Ollama compute TCO verified: 2.5s execution -> ${cost_ollama.total_cost_usd:.6f}")

    # 4. Edge Cases: None tokens, None model
    cost_none = calculate_request_cost(model=None, input_tokens=None, output_tokens=None)
    assert cost_none.total_cost_usd == 0.0
    print("  [+] Edge case verified: None tokens & None model handled safely without crashing")
    print()
    return True


def test_percentile_math() -> bool:
    print("=" * 65)
    print("STEP 2: Testing Exact Percentiles Math (Raw Samples)")
    print("=" * 65)

    raw_samples = [float(i) for i in range(1, 101)]
    p = compute_exact_percentiles(raw_samples)

    assert math.isclose(p.p50, 50.5, rel_tol=1e-3), f"p50 mismatch: {p.p50}"
    assert math.isclose(p.p95, 95.05, rel_tol=1e-3), f"p95 mismatch: {p.p95}"
    assert math.isclose(p.p99, 99.01, rel_tol=1e-3), f"p99 mismatch: {p.p99}"
    assert math.isclose(p.avg, 50.5, rel_tol=1e-3)
    assert math.isclose(p.min, 1.0)
    assert math.isclose(p.max, 100.0)
    assert p.sample_count == 100
    print(f"  [+] Exact percentile math verified on 100 raw samples: p50={p.p50}, p95={p.p95}, p99={p.p99}")

    p_single = compute_exact_percentiles([42.0])
    assert p_single.p50 == 42.0 and p_single.p95 == 42.0 and p_single.sample_count == 1
    p_empty = compute_exact_percentiles([])
    assert p_empty.sample_count == 0 and p_empty.p50 == 0.0
    print("  [+] Edge cases verified: single-sample and empty-sample percentiles")
    print()
    return True


def test_standalone_traceiq_ingestion_and_metrics() -> bool:
    print("=" * 65)
    print("STEP 3: Testing Standalone TraceIQ Server (Ingestion & Analytics)")
    print("=" * 65)

    assert traceiq_app.title == "TraceIQ Observability & Eval API"
    storage = get_storage()
    storage.clear_all()

    client = TestClient(traceiq_app)

    # 1. Health before ingestion
    res_health = client.get("/traceiq/health")
    assert res_health.status_code == 200
    assert res_health.json()["total_traces"] == 0
    print(f"  [+] GET /traceiq/health -> 200 OK: {res_health.json()}")

    # 2. Ingest 30 traces via POST /traceiq/traces
    models = ["gemini-3-flash-preview", "gemini-2.5-pro", "gpt-4o-mini"]
    now_iso = datetime.now(timezone.utc).isoformat()
    expected_total_cost = 0.0

    for i in range(1, 31):
        chosen_model = models[i % len(models)]
        inp_tok = 500 + i * 50
        out_tok = 100 + i * 20
        ret_ms = round(20.0 + (i * 2.5), 2)
        gen_ms = round(150.0 + (i * 12.0), 2)
        tot_ms = round(ret_ms + gen_ms + 10.0, 2)

        payload = {
            "project_name": "pdf-qna-assistant",
            "trace_id": f"ingest_trace_{i:03d}",
            "created_at": now_iso,
            "session_id": f"session_{i % 3}",
            "user_id": f"user_{i % 5}",
            "query": f"Test question #{i} on distributed consensus",
            "answer": f"Synthesized answer #{i}",
            "contexts": [f"Chunk A for question {i}", f"Chunk B for question {i}"],
            "model": chosen_model,
            "status": "error" if i == 13 else "success",
            "error": "Simulated network timeout" if i == 13 else None,
            "total_latency_ms": tot_ms,
            "step_latencies": {"retrieval": ret_ms, "llm-generation": gen_ms},
            "input_tokens": inp_tok,
            "output_tokens": out_tok,
        }
        res_post = client.post("/traceiq/traces", json=payload)
        assert res_post.status_code == 201, f"POST /traceiq/traces failed: {res_post.text}"
        body = res_post.json()
        assert body["status"] == "ingested"
        assert body["trace_id"] == payload["trace_id"]
        assert body["total_cost_usd"] > 0.0
        expected_total_cost += body["total_cost_usd"]

    print("  [+] POST /traceiq/traces ingested 30 payloads and computed USD costs via pricing.py")

    # 3. GET /traceiq/metrics/latency
    res_lat = client.get("/traceiq/metrics/latency?window=24h")
    assert res_lat.status_code == 200, f"Latency endpoint failed: {res_lat.text}"
    lat_data = res_lat.json()
    assert lat_data["sample_count"] == 30
    assert "retrieval" in lat_data["by_component"]
    assert "llm-generation" in lat_data["by_component"]
    assert len(lat_data["top_slowest"]) == 10
    print(
        f"  [+] GET /traceiq/metrics/latency -> 200 OK "
        f"(p50={lat_data['overall']['p50']}ms, p95={lat_data['overall']['p95']}ms, p99={lat_data['overall']['p99']}ms)"
    )

    # 4. GET /traceiq/metrics/cost
    res_cost = client.get("/traceiq/metrics/cost?window=24h")
    assert res_cost.status_code == 200, f"Cost endpoint failed: {res_cost.text}"
    cost_data = res_cost.json()
    assert cost_data["total_requests"] == 30
    assert math.isclose(cost_data["total_cost_usd"], expected_total_cost, rel_tol=1e-3)
    assert "gemini-3-flash-preview" in cost_data["cost_by_model"]
    assert len(cost_data["cost_by_session"]) == 3
    print(
        f"  [+] GET /traceiq/metrics/cost -> 200 OK "
        f"(total_cost=${cost_data['total_cost_usd']:.6f}, budget_alert={cost_data['budget_alert']})"
    )

    # 5. GET /traceiq/traces/recent
    res_recent = client.get("/traceiq/traces/recent?limit=5")
    assert res_recent.status_code == 200
    recent = res_recent.json()
    assert len(recent) == 5
    assert len(recent[0]["contexts"]) == 2
    print(f"  [+] GET /traceiq/traces/recent?limit=5 -> 200 OK (contexts preserved: {len(recent[0]['contexts'])} chunks)")
    print()
    return True


def test_http_telemetry_exporter() -> bool:
    print("=" * 65)
    print("STEP 4: Testing Non-Blocking HTTP Telemetry Exporter & Fallback")
    print("=" * 65)

    # A. Safe fallback when TraceIQ server is unreachable
    with patch.dict(os.environ, {"TRACEIQ_SERVER_URL": "http://127.0.0.1:59999", "TRACEIQ_HTTP_TIMEOUT": "0.2"}):
        with trace_rag_request(query="Fallback test query", session_id="sess_down") as root:
            with trace_retrieval(query="Fallback test query") as ret:
                ret.update(metadata={"latency_ms": 12.0})
            with trace_generation(question="Fallback test query", model="gemini-3-flash-preview") as gen:
                gen.update(
                    output="Safe fallback answer",
                    model="gemini-3-flash-preview",
                    usage_details={"input": 100, "output": 20, "total": 120},
                    metadata={"latency_ms": 50.0},
                )
            root.update(output={"answer": "Safe fallback answer"})
        flush_traces()
    print("  [+] Safe fallback verified: host app completed cleanly while TraceIQ server was down")

    # B. End-to-end HTTP export from trace_rag_request -> standalone TraceIQ server
    tc = TestClient(traceiq_app)

    class _ASGISyncTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            resp = tc.request(
                method=request.method,
                url=str(request.url),
                content=request.content,
                headers=dict(request.headers),
            )
            return httpx.Response(
                status_code=resp.status_code,
                headers=resp.headers,
                content=resp.content,
            )

    sync_transport = _ASGISyncTransport()
    orig_client_cls = httpx.Client

    def _asgi_client_factory(*args, **kwargs):
        kwargs["transport"] = sync_transport
        return orig_client_cls(*args, **kwargs)

    storage = get_storage()
    count_before = storage.get_trace_count()

    with patch.dict(os.environ, {"TRACEIQ_SERVER_URL": "http://127.0.0.1:8001"}):
        with patch("httpx.Client", side_effect=_asgi_client_factory):
            query_text = "What is Raft consensus algorithm?"
            docs = [_MockDoc("Raft separates leader election, log replication, and safety.")]
            with trace_rag_request(
                query=query_text,
                session_id="session_http_export",
                user_id="user_http_export",
            ) as root:
                with trace_retrieval(query=query_text) as ret:
                    time.sleep(0.01)
                    ret.update(
                        output={"chunk_count": 1},
                        metadata={"latency_ms": 18.4, "sources": [{"file": "raft.pdf", "page": 1}]},
                    )
                with trace_generation(question=query_text, docs=docs, model="gemini-3-flash-preview") as gen:
                    time.sleep(0.01)
                    gen.update(
                        output="Raft is a consensus algorithm designed for understandability.",
                        model="gemini-3-flash-preview",
                        usage_details={"input": 1200, "output": 250, "total": 1450},
                        metadata={"latency_ms": 210.6},
                    )
                root.update(output={"answer": "Raft is a consensus algorithm designed for understandability."})

            flush_traces()

    count_after = storage.get_trace_count()
    assert count_after == count_before + 1, f"Expected count +1 (before={count_before}, after={count_after})"

    client = TestClient(traceiq_app)
    latest = client.get("/traceiq/traces/recent?limit=1").json()[0]
    assert latest["query"] == "What is Raft consensus algorithm?"
    assert latest["model"] == "gemini-3-flash-preview"
    assert latest["input_tokens"] == 1200
    assert latest["output_tokens"] == 250
    assert latest["total_cost_usd"] > 0.0
    assert latest["contexts"] == ["Raft separates leader election, log replication, and safety."]
    assert latest["step_latencies"] == {"retrieval": 18.4, "llm-generation": 210.6}

    print("  [+] End-to-end async HTTP export verified:")
    print(f"      Trace ID={latest['trace_id']}, Cost=${latest['total_cost_usd']:.6f}")
    print(f"      Step Latencies={latest['step_latencies']}, Contexts={len(latest['contexts'])} chunk(s)")
    print()
    return True


def test_rag_app_decoupling() -> bool:
    print("=" * 65)
    print("STEP 5: Testing PDF Q&A RAG App Isolation (Port 8000)")
    print("=" * 65)

    import main as rag_main

    rag_client = TestClient(rag_main.app)
    route_paths = {getattr(r, "path", "") for r in rag_main.app.routes}

    assert "/upload" in route_paths, "Missing /upload route on RAG app"
    assert "/chat" in route_paths, "Missing /chat route on RAG app"
    assert not any(p.startswith("/traceiq") for p in route_paths), (
        f"RAG app should not expose /traceiq routes, found: {route_paths}"
    )

    # Confirm /traceiq/health returns 404 on the RAG app
    res = rag_client.get("/traceiq/health")
    assert res.status_code == 404, f"Expected 404 for /traceiq/health on RAG app, got {res.status_code}"

    print("  [+] Confirmed RAG app only exposes its own routes (/upload, /chat)")
    print("  [+] Confirmed GET /traceiq/health on RAG app returns 404 Not Found")
    print()
    return True


def main() -> None:
    print("\n" + "=" * 65)
    print("TraceIQ Standalone Architecture & Phase 2 Verification")
    print("=" * 65 + "\n")

    test_pricing_engine()
    test_percentile_math()
    test_standalone_traceiq_ingestion_and_metrics()
    test_http_telemetry_exporter()
    test_rag_app_decoupling()

    print("=" * 65)
    print("ALL STANDALONE TRACEIQ & PHASE 2 CHECKS PASSED SUCCESSFULLY!")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
