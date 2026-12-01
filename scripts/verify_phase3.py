#!/usr/bin/env python
"""
TraceIQ Phase 3 Verification Script: RAG Quality Evaluation.

Verifies:
1. Deterministic rule checks (non-empty answer, citations, JSON, ground-truth, missing fields).
2. RAGAS semantic evaluation (Faithfulness, Answer Relevancy, Context Precision, Context Recall, Hallucination)
   for grounded vs. hallucinated cases, plus missing contexts/ground_truth/API key edge cases.
3. Evaluation engine & SQLite persistence (`evals` table).
4. Standalone FastAPI endpoints: POST /traceiq/eval/run and GET /traceiq/metrics/quality?window=24h.
"""

import math
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

# Bootstrap paths
_script_dir = os.path.dirname(os.path.abspath(__file__))
_workspace_root = os.path.abspath(os.path.join(_script_dir, ".."))

if _workspace_root not in sys.path:
    sys.path.insert(0, _workspace_root)

# Avoid torch/unsloth AppData policy block in sandbox
if "sentence_transformers" not in sys.modules:
    sys.modules["sentence_transformers"] = None  # type: ignore

from starlette.testclient import TestClient

from traceiq.evals.deterministic import run_deterministic_checks
from traceiq.evals.ragas_eval import evaluate_ragas
from traceiq.server import app as traceiq_app
from traceiq.storage import get_storage


def _mock_metric_result(value: float):
    res = MagicMock()
    res.value = value
    return res


def test_deterministic_checks() -> None:
    print("=" * 65)
    print("STEP 1: Testing Deterministic Quality Checks")
    print("=" * 65)

    # 1. All checks passing
    good = run_deterministic_checks(
        answer='{"summary": "Raft uses leader election [1].", "source": "raft.pdf"}',
        ground_truth="Raft uses leader election",
        require_citations=True,
        require_json=True,
        required_keywords=["leader election", "Raft"],
    )
    assert good.passed is True
    assert good.pass_rate == 1.0
    print(f"  [+] Passing case verified: pass_rate={good.pass_rate}")

    # 2. Missing optional fields handled cleanly (skipped)
    minimal = run_deterministic_checks(answer="Deadlock happens when processes wait circularly.")
    assert minimal.passed is True
    assert minimal.pass_rate == 1.0
    assert minimal.checks["ground_truth_match"].skipped is True
    assert minimal.checks["required_citations"].skipped is True
    assert minimal.checks["valid_json"].skipped is True
    print("  [+] Missing optional fields verified: optional checks marked skipped without failing")

    # 3. Failing cases: empty answer, bad JSON, missing citation, ground_truth mismatch
    bad = run_deterministic_checks(
        answer="This is plain text without citations.",
        ground_truth="Paxos consensus protocol",
        require_citations=True,
        require_json=True,
    )
    assert bad.passed is False
    assert bad.checks["non_empty_answer"].passed is True
    assert bad.checks["required_citations"].passed is False
    assert bad.checks["valid_json"].passed is False
    assert bad.checks["ground_truth_match"].passed is False
    print(f"  [+] Failing case verified: pass_rate={bad.pass_rate} (caught invalid JSON, citations, ground truth)")

    empty = run_deterministic_checks(answer="   ")
    assert empty.passed is False
    assert empty.checks["non_empty_answer"].passed is False
    print("  [+] Empty/whitespace answer caught cleanly")
    print()


def _build_test_ragas_clients():
    from google import genai
    from ragas.embeddings import GoogleEmbeddings
    from ragas.llms import llm_factory

    client = genai.Client(api_key="test-key-offline")
    llm = llm_factory("gemini-2.5-flash", provider="google", client=client)
    emb = GoogleEmbeddings(client=client, model="gemini-embedding-001")
    return llm, emb


def test_ragas_evaluators_and_edge_cases() -> None:
    print("=" * 65)
    print("STEP 2: Testing RAGAS Semantic Evals & Edge Cases")
    print("=" * 65)

    # 1. Missing API key edge case -> must return status="skipped" and None scores (never fake scores)
    with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False):
        with patch("traceiq.evals.ragas_eval.load_traceiq_env"):
            no_key_res = evaluate_ragas(
                query="What is Raft?",
                answer="Raft is a consensus algorithm.",
                contexts=["Raft is a consensus algorithm designed for understandability."],
            )
            assert no_key_res.status == "skipped"
            assert no_key_res.faithfulness is None
            assert no_key_res.hallucination is None
            assert "provider" in no_key_res.errors
            print("  [+] Missing API key edge case verified: status='skipped', scores=None (no fake scores)")

    mock_llm, mock_emb = _build_test_ragas_clients()

    # 2. Grounded case with ground_truth -> high faithfulness, low hallucination
    with (
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.95))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.92))),
        patch("ragas.metrics.collections.ContextPrecision.ascore", new=AsyncMock(return_value=_mock_metric_result(0.90))),
        patch("ragas.metrics.collections.ContextRecall.ascore", new=AsyncMock(return_value=_mock_metric_result(0.88))),
    ):
        grounded = evaluate_ragas(
            query="What is Raft?",
            answer="Raft is a consensus algorithm designed for understandability.",
            contexts=["Raft is a consensus algorithm designed for understandability."],
            ground_truth="Raft is an understandable consensus algorithm.",
            llm=mock_llm,
            embeddings=mock_emb,
        )
        assert grounded.status == "completed"
        assert grounded.faithfulness == 0.95
        assert math.isclose(grounded.hallucination, 0.05, rel_tol=1e-4)
        assert grounded.answer_relevancy == 0.92
        assert grounded.context_precision == 0.90
        assert grounded.context_recall == 0.88
        print(
            f"  [+] Grounded case verified: faithfulness={grounded.faithfulness}, "
            f"hallucination={grounded.hallucination}, relevancy={grounded.answer_relevancy}"
        )

    # 3. Hallucinated case without ground_truth -> uses ContextPrecisionWithoutReference & skips ContextRecall
    with (
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.15))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.40))),
        patch(
            "ragas.metrics.collections.ContextPrecisionWithoutReference.ascore",
            new=AsyncMock(return_value=_mock_metric_result(0.50)),
        ),
    ):
        hallucinated = evaluate_ragas(
            query="What is Raft?",
            answer="Raft was invented in 1972 by NASA for lunar rovers.",
            contexts=["Raft is a consensus algorithm designed for understandability."],
            ground_truth=None,
            llm=mock_llm,
            embeddings=mock_emb,
        )
        assert hallucinated.status == "partial"
        assert hallucinated.faithfulness == 0.15
        assert math.isclose(hallucinated.hallucination, 0.85, rel_tol=1e-4)
        assert hallucinated.context_precision == 0.50
        assert hallucinated.context_recall is None
        assert "context_recall" in hallucinated.errors
        print(
            f"  [+] Hallucinated case (no ground_truth) verified: faithfulness={hallucinated.faithfulness}, "
            f"hallucination={hallucinated.hallucination}, context_recall=None"
        )

    # 4. Missing contexts edge case -> skips context-dependent metrics, scores answer_relevancy
    with patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.85))):
        no_ctx = evaluate_ragas(
            query="What is Raft?",
            answer="Raft is a consensus algorithm.",
            contexts=[],
            llm=mock_llm,
            embeddings=mock_emb,
        )
        assert no_ctx.status == "partial"
        assert no_ctx.faithfulness is None
        assert no_ctx.context_precision is None
        assert no_ctx.context_recall is None
        assert no_ctx.answer_relevancy == 0.85
        print("  [+] Missing contexts edge case verified: skipped context metrics, scored answer_relevancy=0.85")
    print()


def test_eval_endpoints_and_persistence() -> None:
    print("=" * 65)
    print("STEP 3: Testing Eval Persistence & /traceiq/eval/run + /metrics/quality")
    print("=" * 65)

    storage = get_storage()
    storage.clear_all()
    client = TestClient(traceiq_app)

    # 1. Ingest a trace into TraceIQ server
    trace_payload = {
        "trace_id": "trace_eval_test_001",
        "project_name": "pdf-qna-assistant",
        "session_id": "eval-sess-1",
        "query": "How does Raft elect a leader?",
        "answer": "Raft elects a leader using randomized election timeouts and majority votes [1].",
        "contexts": ["In Raft, nodes use randomized election timeouts and majority votes to elect a leader."],
        "model": "gemini-3-flash-preview",
        "status": "success",
        "total_latency_ms": 240.0,
        "step_latencies": {"retrieval": 35.0, "llm-generation": 195.0},
        "input_tokens": 450,
        "output_tokens": 60,
    }
    res_ingest = client.post("/traceiq/traces", json=trace_payload)
    assert res_ingest.status_code == 201

    mock_llm, mock_emb = _build_test_ragas_clients()

    # 2. Evaluate stored trace_id via POST /traceiq/eval/run (Grounded)
    with (
        patch("traceiq.evals.ragas_eval._build_default_ragas_models", return_value=(mock_llm, mock_emb, None)),
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.94))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.91))),
        patch(
            "ragas.metrics.collections.ContextPrecisionWithoutReference.ascore",
            new=AsyncMock(return_value=_mock_metric_result(0.89)),
        ),
    ):
        res_eval1 = client.post(
            "/traceiq/eval/run",
            json={
                "trace_id": "trace_eval_test_001",
                "require_citations": True,
            },
        )
        assert res_eval1.status_code == 201, f"POST /traceiq/eval/run failed: {res_eval1.text}"
        eval1 = res_eval1.json()
        assert eval1["trace_id"] == "trace_eval_test_001"
        assert eval1["deterministic_passed"] is True
        assert eval1["faithfulness"] == 0.94
        assert math.isclose(eval1["hallucination"], 0.06, rel_tol=1e-4)
        print(f"  [+] POST /traceiq/eval/run (by trace_id) -> 201 OK (faithfulness={eval1['faithfulness']})")

    # 3. Evaluate inline hallucinated case via POST /traceiq/eval/run
    with (
        patch("traceiq.evals.ragas_eval._build_default_ragas_models", return_value=(mock_llm, mock_emb, None)),
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.10))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.35))),
        patch("ragas.metrics.collections.ContextPrecision.ascore", new=AsyncMock(return_value=_mock_metric_result(0.60))),
        patch("ragas.metrics.collections.ContextRecall.ascore", new=AsyncMock(return_value=_mock_metric_result(0.50))),
    ):
        res_eval2 = client.post(
            "/traceiq/eval/run",
            json={
                "query": "What is deadlock?",
                "answer": "Deadlock is a type of web browser cookie.",
                "contexts": ["Deadlock occurs when processes hold resources and wait for each other."],
                "ground_truth": "Deadlock is circular waiting for resources.",
                "require_citations": True,
            },
        )
        assert res_eval2.status_code == 201
        eval2 = res_eval2.json()
        assert eval2["deterministic_passed"] is False
        assert eval2["faithfulness"] == 0.10
        assert math.isclose(eval2["hallucination"], 0.90, rel_tol=1e-4)
        print(f"  [+] POST /traceiq/eval/run (inline hallucinated) -> 201 OK (hallucination={eval2['hallucination']})")

    # 4. Verify 404 for unknown trace_id without inline query
    res_404 = client.post("/traceiq/eval/run", json={"trace_id": "nonexistent_trace_id"})
    assert res_404.status_code == 404
    print("  [+] Verified 404 response for unknown trace_id")

    # 5. Verify SQLite persistence and GET /traceiq/metrics/quality?window=24h
    assert storage.get_eval_count() == 2
    res_qual = client.get("/traceiq/metrics/quality?window=24h")
    assert res_qual.status_code == 200, f"GET /traceiq/metrics/quality failed: {res_qual.text}"
    qdata = res_qual.json()

    assert qdata["total_evals"] == 2
    assert qdata["deterministic_pass_rate"] == 0.5
    assert math.isclose(qdata["avg_faithfulness"], 0.52, rel_tol=1e-3)
    assert math.isclose(qdata["avg_hallucination"], 0.48, rel_tol=1e-3)
    assert qdata["hallucination_rate"] == 0.5
    assert len(qdata["lowest_faithfulness_traces"]) == 2
    assert qdata["lowest_faithfulness_traces"][0]["faithfulness"] == 0.10
    assert len(qdata["recent_evals"]) == 2

    print(
        f"  [+] GET /traceiq/metrics/quality?window=24h -> 200 OK:\n"
        f"      total_evals={qdata['total_evals']}, det_pass_rate={qdata['deterministic_pass_rate']}, "
        f"avg_faithfulness={qdata['avg_faithfulness']}, hallucination_rate={qdata['hallucination_rate']}"
    )
    print()


def main() -> None:
    print("\n" + "=" * 65)
    print("TraceIQ Phase 3 - RAG Quality Evaluation Verification")
    print("=" * 65 + "\n")

    test_deterministic_checks()
    test_ragas_evaluators_and_edge_cases()
    test_eval_endpoints_and_persistence()

    print("=" * 65)
    print("ALL PHASE 3 QUALITY EVALUATION CHECKS PASSED SUCCESSFULLY!")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
