#!/usr/bin/env python
"""
TraceIQ Phase 4 Verification Script: Regression Testing, Root-Cause Diagnostics & CI/CD Gates.

Verifies (offline/deterministic mode — no external LLM API keys required):
1. Golden dataset loading (`datasets/golden_rag.json`) & baseline snapshot creation (`POST /traceiq/regression/baseline`).
2. Passing candidate regression run (`POST /traceiq/regression/run`).
3. Failing regressed candidate run with automated root-cause attribution:
   - retrieval_drop, generation_hallucination, relevancy_drop, deterministic_failure,
   - latency_spike (with component bottleneck attribution), and cost_spike.
4. Regression run persistence (`GET /traceiq/regression/runs`).
5. CI gate CLI (`scripts/ci_gate.py`) exit code 0 (PASS) and exit code 1 (FAIL).
"""

import json
import os
import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock, patch

_script_dir = os.path.dirname(os.path.abspath(__file__))
_workspace_root = os.path.abspath(os.path.join(_script_dir, ".."))
if _workspace_root not in sys.path:
    sys.path.insert(0, _workspace_root)

if "sentence_transformers" not in sys.modules:
    sys.modules["sentence_transformers"] = None  # type: ignore

from starlette.testclient import TestClient

from traceiq.regression.baseline import load_baseline_snapshot, load_golden_dataset
from traceiq.server import app as traceiq_app
from traceiq.storage import get_storage


def _mock_metric_result(value: float):
    res = MagicMock()
    res.value = value
    return res


def _build_test_ragas_clients():
    from google import genai
    from ragas.embeddings import GoogleEmbeddings
    from ragas.llms import llm_factory

    client = genai.Client(api_key="test-key-offline")
    llm = llm_factory("gemini-2.5-flash", provider="google", client=client)
    emb = GoogleEmbeddings(client=client, model="gemini-embedding-001")
    return llm, emb


def _healthy_responses():
    return [
        {
            "case_id": "golden_001",
            "query": "What is deadlock prevention?",
            "answer": "Deadlock prevention invalidates at least one of the four Coffman conditions [1].",
            "contexts": ["Deadlock prevention works by invalidating one of the four Coffman conditions."],
            "total_latency_ms": 230.0,
            "step_latencies": {"retrieval": 30.0, "llm-generation": 195.0},
            "input_tokens": 600,
            "output_tokens": 80,
            "model": "gemini-3-flash-preview",
        },
        {
            "case_id": "golden_002",
            "query": "How does Raft elect a leader?",
            "answer": "Raft elects a leader using randomized election timeouts and majority votes [1].",
            "contexts": ["In Raft, nodes use randomized election timeouts and majority votes."],
            "total_latency_ms": 250.0,
            "step_latencies": {"retrieval": 35.0, "llm-generation": 210.0},
            "input_tokens": 650,
            "output_tokens": 90,
            "model": "gemini-3-flash-preview",
        },
        {
            "case_id": "golden_003",
            "query": "What is Retrieval-Augmented Generation (RAG)?",
            "answer": "RAG combines vector retrieval of external documents with LLM generation to ground answers in context.",
            "contexts": ["RAG retrieves relevant external chunks from a vector store and supplies them as context."],
            "total_latency_ms": 220.0,
            "step_latencies": {"retrieval": 25.0, "llm-generation": 190.0},
            "input_tokens": 550,
            "output_tokens": 70,
            "model": "gemini-3-flash-preview",
        },
    ]


def _regressed_responses():
    return [
        {
            "case_id": "golden_001",
            "query": "What is deadlock prevention?",
            "answer": "Deadlock is unrelated to operating systems.",
            "contexts": ["Unrelated networking paragraph."],
            "total_latency_ms": 4250.0,
            "step_latencies": {"retrieval": 40.0, "llm-generation": 4200.0},
            "input_tokens": 250000,
            "output_tokens": 60000,
            "model": "gemini-3-flash-preview",
        },
        {
            "case_id": "golden_002",
            "query": "How does Raft elect a leader?",
            "answer": "Raft uses static round-robin scheduling.",
            "contexts": ["Unrelated database storage engine text."],
            "total_latency_ms": 3850.0,
            "step_latencies": {"retrieval": 38.0, "llm-generation": 3800.0},
            "input_tokens": 250000,
            "output_tokens": 60000,
            "model": "gemini-3-flash-preview",
        },
        {
            "case_id": "golden_003",
            "query": "What is Retrieval-Augmented Generation (RAG)?",
            "answer": "RAG is a CSS layout framework.",
            "contexts": ["Unrelated frontend styling text."],
            "total_latency_ms": 3600.0,
            "step_latencies": {"retrieval": 32.0, "llm-generation": 3550.0},
            "input_tokens": 250000,
            "output_tokens": 60000,
            "model": "gemini-3-flash-preview",
        },
    ]


def test_regression_api_and_root_cause_diagnostics() -> None:
    print("=" * 65)
    print("STEP 1: Testing Baseline Creation & Golden Dataset Loading")
    print("=" * 65)

    storage = get_storage()
    storage.clear_all()

    cases = load_golden_dataset()
    assert len(cases) == 3, f"Expected 3 golden cases, got {len(cases)}"
    print(f"  [+] Loaded {len(cases)} golden cases from datasets/golden_rag.json")

    client = TestClient(traceiq_app)
    mock_llm, mock_emb = _build_test_ragas_clients()

    with (
        patch("traceiq.evals.ragas_eval._build_default_ragas_models", return_value=(mock_llm, mock_emb, None)),
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.94))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.91))),
        patch("ragas.metrics.collections.ContextPrecision.ascore", new=AsyncMock(return_value=_mock_metric_result(0.90))),
        patch("ragas.metrics.collections.ContextRecall.ascore", new=AsyncMock(return_value=_mock_metric_result(0.89))),
    ):
        res_base = client.post(
            "/traceiq/regression/baseline",
            json={
                "baseline_name": "main",
                "responses": _healthy_responses(),
                "run_ragas": True,
            },
        )
        assert res_base.status_code == 201, f"Baseline creation failed: {res_base.text}"
        base_data = res_base.json()
        assert base_data["baseline_name"] == "main"
        assert base_data["sample_count"] == 3
        assert base_data["avg_faithfulness"] == 0.94
        assert base_data["deterministic_pass_rate"] == 1.0
        assert load_baseline_snapshot("main") is not None
        print(
            f"  [+] POST /traceiq/regression/baseline -> 201 OK "
            f"(faithfulness={base_data['avg_faithfulness']}, p95={base_data['p95_latency_ms']}ms)"
        )

    print()
    print("=" * 65)
    print("STEP 2: Testing Passing Candidate Regression Run")
    print("=" * 65)

    with (
        patch("traceiq.evals.ragas_eval._build_default_ragas_models", return_value=(mock_llm, mock_emb, None)),
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.93))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.90))),
        patch("ragas.metrics.collections.ContextPrecision.ascore", new=AsyncMock(return_value=_mock_metric_result(0.89))),
        patch("ragas.metrics.collections.ContextRecall.ascore", new=AsyncMock(return_value=_mock_metric_result(0.88))),
    ):
        res_pass = client.post(
            "/traceiq/regression/run",
            json={
                "baseline_name": "main",
                "responses": _healthy_responses(),
                "run_ragas": True,
            },
        )
        assert res_pass.status_code == 200, f"Passing run failed: {res_pass.text}"
        pass_data = res_pass.json()
        assert pass_data["passed"] is True
        assert pass_data["root_causes"] == []
        print(f"  [+] POST /traceiq/regression/run (healthy) -> passed=True, root_causes=0")

    print()
    print("=" * 65)
    print("STEP 3: Testing Failing Regressed Run & Root-Cause Attribution")
    print("=" * 65)

    with (
        patch("traceiq.evals.ragas_eval._build_default_ragas_models", return_value=(mock_llm, mock_emb, None)),
        patch("ragas.metrics.collections.Faithfulness.ascore", new=AsyncMock(return_value=_mock_metric_result(0.25))),
        patch("ragas.metrics.collections.AnswerRelevancy.ascore", new=AsyncMock(return_value=_mock_metric_result(0.30))),
        patch("ragas.metrics.collections.ContextPrecision.ascore", new=AsyncMock(return_value=_mock_metric_result(0.40))),
        patch("ragas.metrics.collections.ContextRecall.ascore", new=AsyncMock(return_value=_mock_metric_result(0.35))),
    ):
        res_fail = client.post(
            "/traceiq/regression/run",
            json={
                "baseline_name": "main",
                "responses": _regressed_responses(),
                "run_ragas": True,
            },
        )
        assert res_fail.status_code == 200, f"Regressed run failed: {res_fail.text}"
        fail_data = res_fail.json()
        assert fail_data["passed"] is False

        categories = {rc["category"] for rc in fail_data["root_causes"]}
        expected_cats = {
            "retrieval_drop",
            "generation_hallucination",
            "relevancy_drop",
            "deterministic_failure",
            "latency_spike",
            "cost_spike",
        }
        assert expected_cats.issubset(categories), f"Missing root causes: {expected_cats - categories}"

        lat_finding = next(rc for rc in fail_data["root_causes"] if rc["category"] == "latency_spike")
        assert "llm-generation" in lat_finding["explanation"], (
            f"Expected 'llm-generation' bottleneck in explanation: {lat_finding['explanation']}"
        )

        print("  [+] POST /traceiq/regression/run (regressed) -> passed=False")
        for rc in fail_data["root_causes"]:
            print(f"      - [{rc['category']}] {rc['explanation']}")

    print()
    print("=" * 65)
    print("STEP 4: Testing GET /traceiq/regression/runs Persistence")
    print("=" * 65)

    res_runs = client.get("/traceiq/regression/runs?limit=10")
    assert res_runs.status_code == 200
    runs = res_runs.json()
    assert len(runs) == 2
    assert runs[0]["passed"] is False
    assert runs[1]["passed"] is True
    print(f"  [+] GET /traceiq/regression/runs -> 200 OK (persisted {len(runs)} runs)")
    print()


def test_ci_gate_cli_exit_codes() -> None:
    print("=" * 65)
    print("STEP 5: Testing CI/CD Gate CLI (scripts/ci_gate.py) Exit Codes")
    print("=" * 65)

    tmp_dir = os.path.join(_workspace_root, "traceiq_data")
    os.makedirs(tmp_dir, exist_ok=True)
    pass_file = os.path.join(tmp_dir, "_tmp_pass_responses.json")
    fail_file = os.path.join(tmp_dir, "_tmp_fail_responses.json")

    try:
        with open(pass_file, "w", encoding="utf-8") as f:
            json.dump(_healthy_responses(), f)
        with open(fail_file, "w", encoding="utf-8") as f:
            json.dump(_regressed_responses(), f)

        # 1. Passing CI gate -> exit code 0
        proc_pass = subprocess.run(
            [
                sys.executable,
                os.path.join(_workspace_root, "scripts", "ci_gate.py"),
                "--baseline",
                "main",
                "--responses-file",
                pass_file,
                "--no-ragas",
            ],
            cwd=_workspace_root,
            capture_output=True,
            text=True,
        )
        assert proc_pass.returncode == 0, f"Expected exit code 0, got {proc_pass.returncode}:\n{proc_pass.stdout}\n{proc_pass.stderr}"
        print("  [+] scripts/ci_gate.py (healthy candidate) exited with code 0 (PASS)")

        # 2. Failing CI gate -> exit code 1
        proc_fail = subprocess.run(
            [
                sys.executable,
                os.path.join(_workspace_root, "scripts", "ci_gate.py"),
                "--baseline",
                "main",
                "--responses-file",
                fail_file,
                "--no-ragas",
                "--max-p95-latency-ms",
                "1000",
            ],
            cwd=_workspace_root,
            capture_output=True,
            text=True,
        )
        assert proc_fail.returncode == 1, f"Expected exit code 1, got {proc_fail.returncode}:\n{proc_fail.stdout}\n{proc_fail.stderr}"
        print("  [+] scripts/ci_gate.py (regressed candidate) exited with code 1 (FAIL)")
    finally:
        for fp in (pass_file, fail_file):
            if os.path.exists(fp):
                os.remove(fp)

    print()


def main() -> None:
    print("\n" + "=" * 65)
    print("TraceIQ Phase 4 - Regression Testing & CI/CD Gate Verification")
    print("=" * 65 + "\n")

    test_regression_api_and_root_cause_diagnostics()
    test_ci_gate_cli_exit_codes()

    print("=" * 65)
    print("ALL PHASE 4 REGRESSION & CI/CD GATE CHECKS PASSED!")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
