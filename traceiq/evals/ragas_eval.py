"""
TraceIQ RAGAS & Semantic Evaluation Module.

Scores RAG outputs using RAGAS 0.4+:
- Faithfulness (and derived Hallucination = 1 - Faithfulness)
- Answer Relevancy
- Context Precision (with reference when ground_truth is available, or without reference)
- Context Recall (when ground_truth and contexts are available)

Never returns fake or hardcoded scores when evaluators cannot run.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
import math
import os
from typing import Any, Dict, List, Optional, Tuple

from traceiq.config import load_traceiq_env
from traceiq.schemas import RagasScores

logger = logging.getLogger("traceiq.evals.ragas")


def _build_default_ragas_models() -> Tuple[Optional[Any], Optional[Any], Optional[str]]:
    """
    Build RAGAS LLM and Embedding clients from environment variables.
    Supports Gemini (GEMINI_API_KEY / GOOGLE_API_KEY) and OpenAI (OPENAI_API_KEY).
    Returns (llm, embeddings, error_message).
    """
    load_traceiq_env()

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")

    if gemini_key:
        try:
            from google import genai
            from ragas.embeddings import GoogleEmbeddings
            from ragas.llms import llm_factory

            eval_model = os.getenv("TRACEIQ_EVAL_MODEL", "gemini-2.5-flash")
            embed_model = os.getenv("TRACEIQ_EVAL_EMBEDDING_MODEL", "gemini-embedding-001")
            client = genai.Client(api_key=gemini_key)
            llm = llm_factory(eval_model, provider="google", client=client)
            embeddings = GoogleEmbeddings(client=client, model=embed_model)
            return llm, embeddings, None
        except Exception as exc:
            return None, None, f"Failed initializing Gemini RAGAS client: {exc}"

    if openai_key:
        try:
            from openai import OpenAI
            from ragas.embeddings import OpenAIEmbeddings
            from ragas.llms import llm_factory

            eval_model = os.getenv("TRACEIQ_EVAL_MODEL", "gpt-4o-mini")
            embed_model = os.getenv("TRACEIQ_EVAL_EMBEDDING_MODEL", "text-embedding-3-small")
            client = OpenAI(api_key=openai_key)
            llm = llm_factory(eval_model, provider="openai", client=client)
            embeddings = OpenAIEmbeddings(client=client, model=embed_model)
            return llm, embeddings, None
        except Exception as exc:
            return None, None, f"Failed initializing OpenAI RAGAS client: {exc}"

    return (
        None,
        None,
        "No LLM API key configured (set GEMINI_API_KEY, GOOGLE_API_KEY, or OPENAI_API_KEY).",
    )


def _extract_score(result: Any) -> Optional[float]:
    """Safely extract float score in [0.0, 1.0] from RAGAS MetricResult or scalar."""
    if result is None:
        return None
    val = getattr(result, "value", result)
    try:
        fval = float(val)
        if math.isnan(fval) or math.isinf(fval):
            return None
        return round(max(0.0, min(1.0, fval)), 4)
    except (TypeError, ValueError):
        return None


async def evaluate_ragas_async(
    query: str,
    answer: Optional[str],
    contexts: Optional[List[str]] = None,
    ground_truth: Optional[str] = None,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> RagasScores:
    """
    Run RAGAS semantic evaluation asynchronously.
    Gracefully skips metrics whose required inputs or API credentials are missing.
    """
    if not query or not query.strip() or not answer or not answer.strip():
        return RagasScores(
            status="skipped",
            errors={"input": "Query and non-empty answer are required for RAGAS evaluation."},
        )

    clean_contexts = [c.strip() for c in (contexts or []) if isinstance(c, str) and c.strip()]
    has_contexts = len(clean_contexts) > 0
    has_ground_truth = bool(ground_truth and ground_truth.strip())

    if llm is None:
        built_llm, built_emb, err = _build_default_ragas_models()
        if built_llm is None:
            return RagasScores(
                status="skipped",
                errors={"provider": err or "RAGAS LLM provider unavailable."},
            )
        llm = built_llm
        if embeddings is None:
            embeddings = built_emb

    try:
        from ragas.metrics.collections import (
            AnswerRelevancy,
            ContextPrecision,
            ContextPrecisionWithoutReference,
            ContextRecall,
            Faithfulness,
        )
    except Exception as exc:
        return RagasScores(
            status="error",
            errors={"import": f"ragas package unavailable: {exc}"},
        )

    errors: Dict[str, str] = {}
    faithfulness_val: Optional[float] = None
    hallucination_val: Optional[float] = None
    relevancy_val: Optional[float] = None
    precision_val: Optional[float] = None
    recall_val: Optional[float] = None

    # 1. Faithfulness + Hallucination (requires contexts)
    if has_contexts:
        try:
            f_metric = Faithfulness(llm=llm)
            f_res = await f_metric.ascore(
                user_input=query,
                response=answer,
                retrieved_contexts=clean_contexts,
            )
            faithfulness_val = _extract_score(f_res)
            if faithfulness_val is not None:
                hallucination_val = round(1.0 - faithfulness_val, 4)
            else:
                errors["faithfulness"] = "Evaluator returned NaN/None."
        except Exception as exc:
            errors["faithfulness"] = str(exc)
    else:
        errors["faithfulness"] = "Skipped (no retrieved contexts provided)."
        errors["hallucination"] = "Skipped (requires faithfulness/contexts)."

    # 2. Answer Relevancy (requires llm + embeddings)
    if embeddings is not None:
        try:
            ar_metric = AnswerRelevancy(llm=llm, embeddings=embeddings)
            ar_res = await ar_metric.ascore(user_input=query, response=answer)
            relevancy_val = _extract_score(ar_res)
            if relevancy_val is None:
                errors["answer_relevancy"] = "Evaluator returned NaN/None."
        except Exception as exc:
            errors["answer_relevancy"] = str(exc)
    else:
        errors["answer_relevancy"] = "Skipped (no embeddings client available)."

    # 3. Context Precision (with reference if ground_truth present, else without reference)
    if has_contexts:
        try:
            if has_ground_truth:
                cp_metric = ContextPrecision(llm=llm)
                cp_res = await cp_metric.ascore(
                    user_input=query,
                    reference=ground_truth,
                    retrieved_contexts=clean_contexts,
                )
            else:
                cp_metric = ContextPrecisionWithoutReference(llm=llm)
                cp_res = await cp_metric.ascore(
                    user_input=query,
                    response=answer,
                    retrieved_contexts=clean_contexts,
                )
            precision_val = _extract_score(cp_res)
            if precision_val is None:
                errors["context_precision"] = "Evaluator returned NaN/None."
        except Exception as exc:
            errors["context_precision"] = str(exc)
    else:
        errors["context_precision"] = "Skipped (no retrieved contexts provided)."

    # 4. Context Recall (requires both contexts and ground_truth)
    if has_contexts and has_ground_truth:
        try:
            cr_metric = ContextRecall(llm=llm)
            cr_res = await cr_metric.ascore(
                user_input=query,
                retrieved_contexts=clean_contexts,
                reference=ground_truth,
            )
            recall_val = _extract_score(cr_res)
            if recall_val is None:
                errors["context_recall"] = "Evaluator returned NaN/None."
        except Exception as exc:
            errors["context_recall"] = str(exc)
    else:
        missing = []
        if not has_contexts:
            missing.append("contexts")
        if not has_ground_truth:
            missing.append("ground_truth")
        errors["context_recall"] = f"Skipped (missing {', '.join(missing)})."

    computed = [
        v for v in (faithfulness_val, relevancy_val, precision_val, recall_val) if v is not None
    ]
    if not computed:
        status = "error" if errors else "skipped"
    elif errors:
        status = "partial"
    else:
        status = "completed"

    return RagasScores(
        faithfulness=faithfulness_val,
        answer_relevancy=relevancy_val,
        context_precision=precision_val,
        context_recall=recall_val,
        hallucination=hallucination_val,
        status=status,
        errors=errors,
    )


def evaluate_ragas(
    query: str,
    answer: Optional[str],
    contexts: Optional[List[str]] = None,
    ground_truth: Optional[str] = None,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
) -> RagasScores:
    """Synchronous wrapper around evaluate_ragas_async."""
    coro = evaluate_ragas_async(
        query=query,
        answer=answer,
        contexts=contexts,
        ground_truth=ground_truth,
        llm=llm,
        embeddings=embeddings,
    )
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    # If called inside an already-running event loop, execute in a fresh thread
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()
