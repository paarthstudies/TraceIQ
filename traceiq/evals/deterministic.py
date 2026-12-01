"""
TraceIQ Deterministic Quality Checks.

Fast, zero-LLM rule checks for RAG outputs:
- Non-empty answer
- Required citations
- Valid JSON formatting
- Ground-truth match (when ground_truth is provided)
- Required keywords (optional)

Missing optional fields (e.g. ground_truth=None) are marked as skipped
without failing or crashing.
"""

import json
import re
from typing import Dict, List, Optional

from traceiq.schemas import DeterministicCheckResult, DeterministicEvalSummary

_CITATION_PATTERN = re.compile(
    r"(\[\d+\]|\[source[^\]]*\]|\bp(?:age)?\.?\s*\d+\b|source\s*:|\.\b(?:pdf|docx|txt|md)\b)",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def check_non_empty_answer(answer: Optional[str]) -> DeterministicCheckResult:
    """Verify the generated answer is a non-empty, non-whitespace string."""
    if isinstance(answer, str) and len(answer.strip()) > 0:
        return DeterministicCheckResult(
            check_name="non_empty_answer",
            passed=True,
            skipped=False,
            score=1.0,
            details=f"Answer length: {len(answer.strip())} chars",
        )
    return DeterministicCheckResult(
        check_name="non_empty_answer",
        passed=False,
        skipped=False,
        score=0.0,
        details="Answer is None or empty",
    )


def check_required_citations(
    answer: Optional[str],
    require_citations: bool = False,
) -> DeterministicCheckResult:
    """Verify the answer includes source/page citation markers when required."""
    if not require_citations:
        return DeterministicCheckResult(
            check_name="required_citations",
            passed=True,
            skipped=True,
            score=None,
            details="Skipped (require_citations=False)",
        )

    if not answer or not answer.strip():
        return DeterministicCheckResult(
            check_name="required_citations",
            passed=False,
            skipped=False,
            score=0.0,
            details="No answer text to inspect for citations",
        )

    matches = _CITATION_PATTERN.findall(answer)
    if matches:
        return DeterministicCheckResult(
            check_name="required_citations",
            passed=True,
            skipped=False,
            score=1.0,
            details=f"Found citation markers: {matches[:3]}",
        )

    return DeterministicCheckResult(
        check_name="required_citations",
        passed=False,
        skipped=False,
        score=0.0,
        details="Missing required citation markers (e.g., [1], p. 2, Source:, .pdf)",
    )


def check_valid_json(
    answer: Optional[str],
    require_json: bool = False,
) -> DeterministicCheckResult:
    """Verify the answer is valid JSON (stripping optional markdown code fences)."""
    if not require_json:
        return DeterministicCheckResult(
            check_name="valid_json",
            passed=True,
            skipped=True,
            score=None,
            details="Skipped (require_json=False)",
        )

    if not answer or not answer.strip():
        return DeterministicCheckResult(
            check_name="valid_json",
            passed=False,
            skipped=False,
            score=0.0,
            details="Empty answer cannot be parsed as JSON",
        )

    candidate = answer.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
        candidate = re.sub(r"\s*```$", "", candidate).strip()

    try:
        json.loads(candidate)
        return DeterministicCheckResult(
            check_name="valid_json",
            passed=True,
            skipped=False,
            score=1.0,
            details="Valid JSON payload",
        )
    except Exception as exc:
        return DeterministicCheckResult(
            check_name="valid_json",
            passed=False,
            skipped=False,
            score=0.0,
            details=f"Invalid JSON: {exc}",
        )


def check_ground_truth_match(
    answer: Optional[str],
    ground_truth: Optional[str] = None,
) -> DeterministicCheckResult:
    """
    Compare answer against optional ground_truth using normalized containment
    and token overlap. Skipped gracefully if ground_truth is None or empty.
    """
    if ground_truth is None or not ground_truth.strip():
        return DeterministicCheckResult(
            check_name="ground_truth_match",
            passed=True,
            skipped=True,
            score=None,
            details="Skipped (no ground_truth provided)",
        )

    if not answer or not answer.strip():
        return DeterministicCheckResult(
            check_name="ground_truth_match",
            passed=False,
            skipped=False,
            score=0.0,
            details="Empty answer does not match ground_truth",
        )

    norm_ans = _normalize_text(answer)
    norm_gt = _normalize_text(ground_truth)

    if norm_gt in norm_ans or norm_ans == norm_gt:
        return DeterministicCheckResult(
            check_name="ground_truth_match",
            passed=True,
            skipped=False,
            score=1.0,
            details="Normalized ground_truth matched in answer",
        )

    # Token overlap fallback metric for diagnostics
    gt_tokens = set(re.findall(r"\w+", norm_gt))
    ans_tokens = set(re.findall(r"\w+", norm_ans))
    overlap = len(gt_tokens & ans_tokens) / max(len(gt_tokens), 1)

    passed = overlap >= 0.75
    return DeterministicCheckResult(
        check_name="ground_truth_match",
        passed=passed,
        skipped=False,
        score=round(overlap, 4),
        details=f"Token recall against ground_truth: {overlap:.2%}",
    )


def check_required_keywords(
    answer: Optional[str],
    required_keywords: Optional[List[str]] = None,
) -> DeterministicCheckResult:
    """Verify all required keywords appear in the answer (case-insensitive)."""
    if not required_keywords:
        return DeterministicCheckResult(
            check_name="required_keywords",
            passed=True,
            skipped=True,
            score=None,
            details="Skipped (no required_keywords specified)",
        )

    if not answer or not answer.strip():
        return DeterministicCheckResult(
            check_name="required_keywords",
            passed=False,
            skipped=False,
            score=0.0,
            details="Empty answer missing required keywords",
        )

    lower_ans = answer.lower()
    missing = [kw for kw in required_keywords if kw.lower() not in lower_ans]
    if not missing:
        return DeterministicCheckResult(
            check_name="required_keywords",
            passed=True,
            skipped=False,
            score=1.0,
            details=f"All {len(required_keywords)} required keyword(s) present",
        )

    return DeterministicCheckResult(
        check_name="required_keywords",
        passed=False,
        skipped=False,
        score=round((len(required_keywords) - len(missing)) / len(required_keywords), 4),
        details=f"Missing keywords: {missing}",
    )


def run_deterministic_checks(
    answer: Optional[str],
    ground_truth: Optional[str] = None,
    require_citations: bool = False,
    require_json: bool = False,
    required_keywords: Optional[List[str]] = None,
) -> DeterministicEvalSummary:
    """Execute all deterministic checks and summarize pass/fail rate."""
    results: List[DeterministicCheckResult] = [
        check_non_empty_answer(answer),
        check_required_citations(answer, require_citations=require_citations),
        check_valid_json(answer, require_json=require_json),
        check_ground_truth_match(answer, ground_truth=ground_truth),
        check_required_keywords(answer, required_keywords=required_keywords),
    ]

    checks_map: Dict[str, DeterministicCheckResult] = {r.check_name: r for r in results}
    active = [r for r in results if not r.skipped]

    if not active:
        return DeterministicEvalSummary(passed=True, pass_rate=1.0, checks=checks_map)

    passed_count = sum(1 for r in active if r.passed)
    pass_rate = round(passed_count / len(active), 4)
    overall_passed = all(r.passed for r in active)

    return DeterministicEvalSummary(
        passed=overall_passed,
        pass_rate=pass_rate,
        checks=checks_map,
    )
