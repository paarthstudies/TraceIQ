#!/usr/bin/env python
"""
TraceIQ CI/CD Regression Gate CLI.

Evaluates a candidate RAG endpoint or candidate responses JSON against a named
TraceIQ baseline, prints deltas + automated root-cause diagnostics, and exits
with code 0 (PASS) or 1 (FAIL).

Examples:
    python scripts/ci_gate.py --baseline main --responses-file candidate.json --no-ragas
    python scripts/ci_gate.py --baseline main --target-url http://127.0.0.1:8000 --server-url http://127.0.0.1:8001
"""

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

import httpx

_script_dir = os.path.dirname(os.path.abspath(__file__))
_workspace_root = os.path.abspath(os.path.join(_script_dir, ".."))
if _workspace_root not in sys.path:
    sys.path.insert(0, _workspace_root)

if "sentence_transformers" not in sys.modules:
    sys.modules["sentence_transformers"] = None  # type: ignore

from traceiq.regression.baseline import load_baseline_snapshot
from traceiq.regression.engine import create_baseline_async, run_regression
from traceiq.schemas import (
    CandidateItemResponse,
    RegressionBaselineRequest,
    RegressionRunRequest,
    RegressionThresholds,
)


def _load_responses_file(path: Optional[str]) -> Optional[List[CandidateItemResponse]]:
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, list):
        raise ValueError(f"Responses file {path} must contain a JSON array.")
    return [CandidateItemResponse(**item) for item in raw]


def _print_report(result: Dict[str, Any]) -> None:
    passed = result["passed"]
    status_str = "PASS" if passed else "FAIL"
    print("\n" + "=" * 70)
    print(f"TraceIQ CI/CD Regression Gate: [{status_str}]")
    print("=" * 70)
    print(f"  Run ID        : {result.get('run_id')}")
    print(f"  Baseline      : {result.get('baseline_name')}")
    print(f"  Project       : {result.get('project_name')}")

    summary = result.get("summary_metrics") or {}
    base = result.get("baseline_metrics") or {}
    deltas = result.get("deltas") or {}

    print("\n  Metrics Comparison:")
    for key in (
        "deterministic_pass_rate",
        "avg_faithfulness",
        "avg_relevancy",
        "avg_context_precision",
        "avg_context_recall",
        "p95_latency_ms",
        "total_cost_usd",
    ):
        b_val = base.get(key)
        c_val = summary.get(key)
        d_val = deltas.get(key)
        print(f"    {key:<25} baseline={b_val} | candidate={c_val} | delta={d_val}")

    root_causes = result.get("root_causes") or []
    if root_causes:
        print("\n  Root-Cause Diagnostics:")
        for idx, rc in enumerate(root_causes, start=1):
            print(f"    {idx}. [{rc.get('category')}] ({rc.get('severity')}) {rc.get('explanation')}")
            if rc.get("affected_cases"):
                print(f"       Affected cases: {rc['affected_cases']}")
    else:
        print("\n  No regressions or threshold breaches detected.")

    print("=" * 70 + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="TraceIQ CI/CD Regression Gate")
    parser.add_argument("--baseline", default="main", help="Baseline snapshot name")
    parser.add_argument("--project", default="pdf-qna-assistant", help="Project name")
    parser.add_argument("--dataset", default=None, help="Path to golden dataset JSON")
    parser.add_argument("--target-url", default=None, help="Target RAG HTTP base URL (e.g. http://127.0.0.1:8000)")
    parser.add_argument("--responses-file", default=None, help="Optional JSON file of candidate responses")
    parser.add_argument("--server-url", default=None, help="Optional TraceIQ server URL (runs locally in-process if omitted)")
    parser.add_argument("--create-baseline-if-missing", action="store_true", help="Create baseline if not found")
    parser.add_argument("--no-ragas", action="store_true", help="Disable LLM-based RAGAS checks (deterministic + latency/cost only)")
    parser.add_argument("--min-faithfulness", type=float, default=0.70)
    parser.add_argument("--min-relevancy", type=float, default=0.70)
    parser.add_argument("--max-quality-drop", type=float, default=0.10)
    parser.add_argument("--max-p95-latency-ms", type=float, default=3000.0)
    parser.add_argument("--max-cost-usd", type=float, default=0.10)
    parser.add_argument("--min-deterministic-pass-rate", type=float, default=0.80)
    args = parser.parse_args()

    try:
        responses = _load_responses_file(args.responses_file)
        thresholds = RegressionThresholds(
            min_faithfulness=args.min_faithfulness,
            min_relevancy=args.min_relevancy,
            max_quality_drop=args.max_quality_drop,
            max_p95_latency_ms=args.max_p95_latency_ms,
            max_cost_usd=args.max_cost_usd,
            min_deterministic_pass_rate=args.min_deterministic_pass_rate,
        )

        if args.server_url:
            base_url = args.server_url.rstrip("/")
            payload: Dict[str, Any] = {
                "baseline_name": args.baseline,
                "project_name": args.project,
                "dataset_path": args.dataset,
                "target_url": args.target_url,
                "responses": [r.model_dump() for r in responses] if responses else None,
                "run_ragas": not args.no_ragas,
                "thresholds": thresholds.model_dump(),
            }
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(f"{base_url}/traceiq/regression/run", json=payload)
                if resp.status_code == 404 and args.create_baseline_if_missing:
                    b_resp = client.post(
                        f"{base_url}/traceiq/regression/baseline",
                        json={
                            "baseline_name": args.baseline,
                            "project_name": args.project,
                            "dataset_path": args.dataset,
                            "target_url": args.target_url,
                            "responses": payload["responses"],
                            "run_ragas": not args.no_ragas,
                        },
                    )
                    b_resp.raise_for_status()
                    resp = client.post(f"{base_url}/traceiq/regression/run", json=payload)
                resp.raise_for_status()
                result_dict = resp.json()
        else:
            if load_baseline_snapshot(args.baseline) is None:
                if args.create_baseline_if_missing:
                    import asyncio

                    asyncio.run(
                        create_baseline_async(
                            RegressionBaselineRequest(
                                baseline_name=args.baseline,
                                project_name=args.project,
                                dataset_path=args.dataset,
                                target_url=args.target_url,
                                responses=responses,
                                run_ragas=not args.no_ragas,
                            )
                        )
                    )
                else:
                    print(f"[ERROR] Baseline '{args.baseline}' not found.", file=sys.stderr)
                    return 1

            reg_res = run_regression(
                RegressionRunRequest(
                    baseline_name=args.baseline,
                    project_name=args.project,
                    dataset_path=args.dataset,
                    target_url=args.target_url,
                    responses=responses,
                    run_ragas=not args.no_ragas,
                    thresholds=thresholds,
                )
            )
            result_dict = reg_res.model_dump()

        _print_report(result_dict)
        return 0 if result_dict.get("passed") else 1

    except Exception as exc:
        print(f"[ERROR] TraceIQ CI gate failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
