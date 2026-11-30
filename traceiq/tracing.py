"""
TraceIQ Tracing Module.

Provides instrumentation wrappers around modern Langfuse Python SDK with:
- Safe no-op fallback when LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are unset
- Context managers for root span (`rag-request`), child retrieval span (`as_type="span"`),
  and child LLM generation (`as_type="generation"`)
- Token usage and model name extraction from LangChain response metadata
- Lifespan flush and shutdown lifecycle utilities
"""

import contextlib
import logging
import time
from typing import Any, Dict, Generator, List, Optional, Union

from traceiq.config import get_config, is_langfuse_enabled
from traceiq.schemas import TokenUsage

logger = logging.getLogger("traceiq")


class NoOpObservation:
    """Safe fallback observation that performs no-op operations."""

    def __init__(self, name: str = "noop", obs_type: str = "span") -> None:
        self.name = name
        self.obs_type = obs_type
        self.id = "noop-obs-id"
        self.trace_id = "noop-trace-id"

    def update(self, *args: Any, **kwargs: Any) -> "NoOpObservation":
        return self

    def end(self, *args: Any, **kwargs: Any) -> None:
        pass

    def score(self, *args: Any, **kwargs: Any) -> None:
        pass

    def score_trace(self, *args: Any, **kwargs: Any) -> None:
        pass

    def set_trace_as_public(self, *args: Any, **kwargs: Any) -> None:
        pass

    def set_trace_io(self, *args: Any, **kwargs: Any) -> None:
        pass


class NoOpClient:
    """Safe fallback client used when Langfuse credentials are not provided."""

    def __init__(self) -> None:
        self._tracing_enabled = False

    @contextlib.contextmanager
    def start_as_current_observation(
        self,
        *,
        name: str,
        as_type: str = "span",
        input: Optional[Any] = None,
        output: Optional[Any] = None,
        metadata: Optional[Any] = None,
        model: Optional[str] = None,
        usage_details: Optional[Dict[str, int]] = None,
        **kwargs: Any,
    ) -> Generator[NoOpObservation, None, None]:
        yield NoOpObservation(name=name, obs_type=as_type)

    def flush(self) -> None:
        pass

    def shutdown(self) -> None:
        pass


_ACTIVE_CLIENT: Optional[Union[NoOpClient, Any]] = None


def get_client() -> Union[NoOpClient, Any]:
    """
    Get the Langfuse client if configured, or a safe NoOpClient fallback.
    Prevents authentication crashes or unwanted network overhead when keys are unset.
    """
    global _ACTIVE_CLIENT
    if _ACTIVE_CLIENT is not None:
        return _ACTIVE_CLIENT

    config = get_config()
    if not config.is_enabled:
        _ACTIVE_CLIENT = NoOpClient()
        return _ACTIVE_CLIENT

    try:
        from langfuse import get_client as _lf_get_client

        # Modern langfuse SDK automatically picks up LANGFUSE_PUBLIC_KEY,
        # LANGFUSE_SECRET_KEY, and LANGFUSE_HOST from os.environ
        _ACTIVE_CLIENT = _lf_get_client()
        return _ACTIVE_CLIENT
    except Exception as e:
        logger.warning(
            "Failed to initialize Langfuse client: %s. Falling back to NoOpClient.", e
        )
        _ACTIVE_CLIENT = NoOpClient()
        return _ACTIVE_CLIENT


@contextlib.contextmanager
def propagate_attributes(
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    tags: Optional[List[str]] = None,
    trace_name: Optional[str] = None,
    environment: Optional[str] = None,
    **kwargs: Any,
) -> Generator[Any, None, None]:
    """
    Context manager to propagate trace attributes (user_id, session_id, metadata, tags).
    Falls back gracefully when Langfuse is not enabled.
    """
    if is_langfuse_enabled():
        ctx_mgr = None
        try:
            from langfuse import propagate_attributes as _lf_propagate

            ctx_mgr = _lf_propagate(
                user_id=user_id,
                session_id=session_id,
                metadata=metadata,
                tags=tags,
                trace_name=trace_name,
                environment=environment or get_config().environment,
                **kwargs,
            )
        except Exception as e:
            logger.debug("Error preparing propagate_attributes: %s", e)

        if ctx_mgr is not None:
            with ctx_mgr as ctx:
                yield ctx
            return

    yield None


def flush_traces() -> None:
    """Flush pending traces to the Langfuse backend."""
    if not is_langfuse_enabled():
        return
    client = get_client()
    if hasattr(client, "flush"):
        try:
            client.flush()
        except Exception as e:
            logger.warning("Error during trace flush: %s", e)


def shutdown_tracing() -> None:
    """Shutdown Langfuse exporter gracefully."""
    if not is_langfuse_enabled():
        return
    client = get_client()
    if hasattr(client, "shutdown"):
        try:
            client.shutdown()
        except Exception as e:
            logger.warning("Error during trace shutdown: %s", e)


def extract_token_usage(response: Any) -> Optional[Dict[str, int]]:
    """
    Extract real token usage from a LangChain AIMessage response.
    Never returns fake or hardcoded values. Returns None if provider doesn't report tokens.
    """
    if response is None:
        return None

    # 1. Standard LangChain AIMessage.usage_metadata
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict) and usage:
        input_tokens = usage.get("input_tokens") or usage.get("prompt_tokens")
        output_tokens = usage.get("output_tokens") or usage.get("completion_tokens")
        total_tokens = usage.get("total_tokens")

        usage_details: Dict[str, int] = {}
        if input_tokens is not None:
            usage_details["input"] = int(input_tokens)
        if output_tokens is not None:
            usage_details["output"] = int(output_tokens)
        if total_tokens is not None:
            usage_details["total"] = int(total_tokens)

        if usage_details:
            return usage_details

    # 2. Check response_metadata (provider-specific payload)
    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        tu = resp_meta.get("token_usage") or resp_meta.get("usage_metadata")
        if isinstance(tu, dict):
            input_tokens = (
                tu.get("prompt_token_count")
                or tu.get("prompt_tokens")
                or tu.get("input_tokens")
            )
            output_tokens = (
                tu.get("candidates_token_count")
                or tu.get("completion_tokens")
                or tu.get("output_tokens")
            )
            total_tokens = tu.get("total_token_count") or tu.get("total_tokens")

            usage_details = {}
            if input_tokens is not None:
                usage_details["input"] = int(input_tokens)
            if output_tokens is not None:
                usage_details["output"] = int(output_tokens)
            if total_tokens is not None:
                usage_details["total"] = int(total_tokens)

            if usage_details:
                return usage_details

    return None


def extract_model_name(response: Any = None, llm: Any = None) -> Optional[str]:
    """
    Extract real model name from LLM response or LLM client instance.
    Never returns hardcoded strings.
    """
    if response is not None:
        resp_meta = getattr(response, "response_metadata", None)
        if isinstance(resp_meta, dict):
            model = resp_meta.get("model_name") or resp_meta.get("model")
            if model:
                return str(model)

    if llm is not None:
        model = getattr(llm, "model", None) or getattr(llm, "model_name", None)
        if model:
            return str(model)

    return None


@contextlib.contextmanager
def trace_rag_request(
    query: str,
    retrieval_query: Optional[str] = None,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    name: str = "rag-request",
    metadata: Optional[Dict[str, Any]] = None,
) -> Generator[Any, None, None]:
    """
    Root span wrapper for end-to-end RAG request.
    Captures query, rewritten retrieval query, session/user ID, total latency, and errors.
    """
    client = get_client()
    start_time = time.perf_counter()

    base_metadata: Dict[str, Any] = {
        "retrieval_query": retrieval_query or query,
    }
    if metadata:
        base_metadata.update(metadata)

    input_data = {"query": query}
    if retrieval_query and retrieval_query != query:
        input_data["retrieval_query"] = retrieval_query

    with propagate_attributes(
        user_id=user_id,
        session_id=session_id,
        trace_name=name,
    ):
        with client.start_as_current_observation(
            name=name,
            as_type="span",
            input=input_data,
            metadata=base_metadata,
        ) as span:
            try:
                yield span
            except Exception as e:
                total_latency_ms = (time.perf_counter() - start_time) * 1000
                span.update(
                    level="ERROR",
                    status_message=str(e),
                    metadata={
                        "total_latency_ms": round(total_latency_ms, 2),
                        "error": str(e),
                        "error_type": type(e).__name__,
                    },
                )
                raise


@contextlib.contextmanager
def trace_retrieval(
    query: str,
    name: str = "retrieval",
    metadata: Optional[Dict[str, Any]] = None,
) -> Generator[Any, None, None]:
    """
    Child span observation wrapping retrieval.
    Records latency (ms), retrieved chunk count, chunk previews, and extracted sources.
    """
    client = get_client()
    start_time = time.perf_counter()

    init_metadata = {"query": query}
    if metadata:
        init_metadata.update(metadata)

    with client.start_as_current_observation(
        name=name,
        as_type="span",
        input={"query": query},
        metadata=init_metadata,
    ) as span:
        try:
            yield span
        except Exception as e:
            latency_ms = (time.perf_counter() - start_time) * 1000
            span.update(
                level="ERROR",
                status_message=str(e),
                metadata={
                    "latency_ms": round(latency_ms, 2),
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            raise


@contextlib.contextmanager
def trace_generation(
    question: str,
    docs: Optional[List[Any]] = None,
    history: Optional[str] = None,
    name: str = "llm-generation",
    model: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Generator[Any, None, None]:
    """
    Child generation observation wrapping LLM answer generation.
    Records latency (ms), real model name, real input/output token usage, prompt/context inputs, and output.
    """
    client = get_client()
    start_time = time.perf_counter()

    context_str = ""
    if docs:
        context_str = "\n\n".join(getattr(d, "page_content", str(d)) for d in docs)

    input_payload = {
        "question": question,
        "context": context_str,
        "history": history or "No previous conversation.",
    }

    init_metadata = metadata.copy() if metadata else {}

    with client.start_as_current_observation(
        name=name,
        as_type="generation",
        input=input_payload,
        model=model,
        metadata=init_metadata,
    ) as gen_obs:
        try:
            yield gen_obs
        except Exception as e:
            latency_ms = (time.perf_counter() - start_time) * 1000
            gen_obs.update(
                level="ERROR",
                status_message=str(e),
                metadata={
                    "latency_ms": round(latency_ms, 2),
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            raise
