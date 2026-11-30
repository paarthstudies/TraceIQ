#!/usr/bin/env python
"""
TraceIQ Phase 1 Smoke Test Script.

Tests end-to-end trace emission, context nesting, safe no-op fallback,
and FastAPI integration for the RAG assistant.

Usage:
    python scripts/smoke_trace.py
"""

import os
import sys
import time
from typing import Any, List
from unittest.mock import MagicMock

# Ensure workspace root and backend directory are on sys.path
_script_dir = os.path.dirname(os.path.abspath(__file__))
_workspace_root = os.path.abspath(os.path.join(_script_dir, ".."))
_backend_dir = os.path.join(_workspace_root, "PDF qna Assistant", "backend")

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

import traceiq
from traceiq import (
    extract_model_name,
    extract_token_usage,
    flush_traces,
    get_client,
    get_config,
    is_langfuse_enabled,
    propagate_attributes,
    trace_generation,
    trace_rag_request,
    trace_retrieval,
)
from traceiq.schemas import TokenUsage


class MockDoc:
    """Mock document matching LangChain Document interface."""

    def __init__(self, page_content: str, source: str = "sample_paper.pdf", page: int = 1):
        self.page_content = page_content
        self.metadata = {"source": source, "page": page}


def test_configuration() -> bool:
    """Test environment loading and TraceIQ config status."""
    print("=" * 60)
    print("STEP 1: Checking TraceIQ Configuration & Environment")
    print("=" * 60)

    config = get_config()
    print(f"  Langfuse Host       : {config.host}")
    print(f"  Environment         : {config.environment}")
    print(f"  Public Key Set      : {'Yes' if config.public_key else 'No'}")
    print(f"  Secret Key Set      : {'Yes' if config.secret_key else 'No'}")
    print(f"  TraceIQ Status      : {'ENABLED (Live Langfuse)' if config.is_enabled else 'ACTIVE (Safe No-Op Fallback)'}")
    print()
    return True


def test_core_tracing() -> bool:
    """Test root span and child observations (retrieval span + LLM generation)."""
    print("=" * 60)
    print("STEP 2: Testing Core TraceIQ Observations & Hierarchy")
    print("=" * 60)

    test_query = "What is deadlock prevention?"
    rewritten_query = "deadlock concepts What is deadlock prevention?"
    session_id = "test-session-001"
    user_id = "test-user-42"

    t0 = time.perf_counter()

    # Root span: rag-request
    with trace_rag_request(
        query=test_query,
        retrieval_query=rewritten_query,
        session_id=session_id,
        user_id=user_id,
        metadata={"test_mode": True},
    ) as root:
        span_id = getattr(root, "id", "noop")
        print(f"  [+] Created root span: rag-request (id={span_id})")

        # Child 1: retrieval span
        with trace_retrieval(query=rewritten_query) as ret:
            mock_docs = [
                MockDoc("Deadlock prevention works by invalidating one of the Coffman conditions.", page=2),
                MockDoc("Hold and wait can be prevented by requiring processes to request all resources at once.", page=3),
            ]
            ret_latency = 45.2
            sources = [{"file": "sample_paper.pdf", "page": 3}, {"file": "sample_paper.pdf", "page": 4}]
            previews = [d.page_content[:100] for d in mock_docs]

            ret.update(
                output={"chunk_count": len(mock_docs), "sources": sources},
                metadata={
                    "latency_ms": ret_latency,
                    "chunk_count": len(mock_docs),
                    "chunks_preview": previews,
                    "sources": sources,
                },
            )
            print(f"  [+] Created retrieval span: retrieval (chunks={len(mock_docs)}, latency={ret_latency}ms)")

        # Child 2: LLM generation observation
        with trace_generation(
            question=test_query,
            docs=mock_docs,
            history="No previous conversation.",
            model="gemini-3-flash-preview",
        ) as gen:
            gen_latency = 312.8
            mock_answer = "Deadlock prevention ensures that at least one of the four necessary Coffman conditions cannot hold."
            real_usage = {"input": 128, "output": 34, "total": 162}

            gen.update(
                output=mock_answer,
                model="gemini-3-flash-preview",
                usage_details=real_usage,
                metadata={"latency_ms": gen_latency},
            )
            print(f"  [+] Created generation observation: llm-generation (model=gemini-3-flash-preview, tokens={real_usage})")

        total_latency = (time.perf_counter() - t0) * 1000
        root.update(
            output={"answer": mock_answer},
            metadata={"total_latency_ms": round(total_latency, 2)},
        )
        print(f"  [+] Completed root span in {round(total_latency, 2)}ms")

    flush_traces()
    print("  [+] Flushed telemetry cleanly via flush_traces()")
    print()
    return True


def test_token_and_model_extractors() -> bool:
    """Test extraction of real model names and real token counts."""
    print("=" * 60)
    print("STEP 3: Testing Token & Model Extraction from LangChain")
    print("=" * 60)

    # 1. LangChain AIMessage with standard usage_metadata
    mock_response = MagicMock()
    mock_response.usage_metadata = {"input_tokens": 150, "output_tokens": 42, "total_tokens": 192}
    mock_response.response_metadata = {"model_name": "gemini-3-flash-preview"}

    usage = extract_token_usage(mock_response)
    model = extract_model_name(mock_response)

    assert usage == {"input": 150, "output": 42, "total": 192}, f"Unexpected usage: {usage}"
    assert model == "gemini-3-flash-preview", f"Unexpected model: {model}"
    print(f"  [+] Successfully extracted usage: {usage}")
    print(f"  [+] Successfully extracted model: {model}")

    # 2. Provider with no token metadata (should return None, never fake counts)
    mock_empty = MagicMock()
    mock_empty.usage_metadata = None
    mock_empty.response_metadata = {}
    empty_usage = extract_token_usage(mock_empty)
    assert empty_usage is None, "Extractor must return None when provider omits tokens!"
    print("  [+] Confirmed provider omission edge case returns None (no fake tokens)")
    print()
    return True


def test_fastapi_app_routes() -> bool:
    """Test instrumented FastAPI app with TestClient."""
    print("=" * 60)
    print("STEP 4: Testing Instrumented FastAPI App & Lifespan")
    print("=" * 60)

    from starlette.testclient import TestClient
    import main as app_module
    import rag.retriever
    import rag.chain

    client = TestClient(app_module.app)

    # 1. Test /chat without uploaded document -> should return 400 and trace error
    res = client.post("/chat", json={"question": "What is OS?"})
    assert res.status_code == 400, f"Expected 400, got {res.status_code}"
    print("  [+] Verified /chat 400 error when retriever is uninitialized")

    # 2. Simulate active retriever and chain to test full /chat trace flow
    mock_retriever = MagicMock()
    mock_retriever.invoke.return_value = [
        MockDoc("Deadlock occurs when processes wait on each other.", source="os.pdf", page=1)
    ]
    mock_llm = MagicMock()
    mock_llm.model = "gemini-3-flash-preview"
    mock_llm.model_name = "gemini-3-flash-preview"

    mock_ai_msg = MagicMock()
    mock_ai_msg.content = "A deadlock is a situation where a set of processes are blocked."
    mock_ai_msg.usage_metadata = {"input_tokens": 85, "output_tokens": 20, "total_tokens": 105}
    mock_ai_msg.response_metadata = {"model_name": "gemini-3-flash-preview"}

    # Mock rag and retriever internals
    original_retriever = rag.retriever.get_retriever()
    original_llm = rag.chain.get_llm()
    try:
        rag.retriever._retriever = mock_retriever
        rag.chain._llm = mock_llm

        # Patch generate_answer to return our mock msg when called with return_details
        def fake_generate_answer(q, docs, history="No previous conversation.", return_details=False):
            if return_details:
                return mock_ai_msg.content, mock_ai_msg
            return mock_ai_msg.content

        original_gen = app_module.generate_answer
        app_module.generate_answer = fake_generate_answer

        chat_payload = {
            "question": "What is a deadlock?",
            "session_id": "session-xyz",
            "user_id": "user-abc",
        }
        res = client.post("/chat", json=chat_payload)
        assert res.status_code == 200, f"Expected 200, got {res.status_code}: {res.text}"

        data = res.json()
        assert "answer" in data
        assert "sources" in data
        assert "retrieved_chunks" in data
        print("  [+] Successfully executed /chat request through full instrumentation pipeline")
        print(f"      Answer: {data['answer'][:60]}...")
        print(f"      Sources: {data['sources']}")
        print(f"      Retrieved Chunks: {len(data['retrieved_chunks'])}")

    finally:
        rag.retriever._retriever = original_retriever
        rag.chain._llm = original_llm
        if "original_gen" in locals():
            app_module.generate_answer = original_gen

    print()
    return True


def main():
    print("\n" + "=" * 60)
    print("TraceIQ Phase 1 - End-to-End Tracing Verification")
    print("=" * 60 + "\n")

    test_configuration()
    test_core_tracing()
    test_token_and_model_extractors()
    test_fastapi_app_routes()

    print("=" * 60)
    print("ALL PHASE 1 TRACEIQ CHECKS PASSED SUCCESSFULLY!")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
