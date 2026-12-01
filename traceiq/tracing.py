"""
TraceIQ Tracing Module.

Provides instrumentation wrappers around modern Langfuse Python SDK with:
- Safe no-op fallback when LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are unset
- Context managers for root span (`rag-request`), child retrieval span (`as_type="span"`),
  and child LLM generation (`as_type="generation"`)
- Token usage and model name extraction from LangChain response metadata
- Lifespan flush and shutdown lifecycle utilities
"""

from concurrent.futures import Future, ThreadPoolExecutor, wait
import contextlib
import contextvars
from datetime import datetime, timezone
import logging
import os
import threading
import time
from typing import Any, Dict, Generator, List, Optional, Set, Union
import uuid

from traceiq.config import get_config, is_langfuse_enabled
from traceiq.pricing import calculate_request_cost
from traceiq.schemas import CostBreakdown, TokenUsage

logger = logging.getLogger("traceiq")

_CURRENT_ROOT_SPAN: contextvars.ContextVar[Optional["RootSpanWrapper"]] = contextvars.ContextVar(
    "_CURRENT_ROOT_SPAN", default=None
)

_HTTP_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="traceiq-http")
_PENDING_EXPORTS: Set[Future] = set()
_PENDING_LOCK = threading.Lock()


def _on_export_done(fut: Future) -> None:
    with _PENDING_LOCK:
        _PENDING_EXPORTS.discard(fut)


def _post_trace_http(payload: Dict[str, Any], server_url: str, timeout: float) -> None:
    """Send trace telemetry payload to the standalone TraceIQ server."""
    url = f"{server_url.rstrip('/')}/traceiq/traces"
    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            if resp.status_code >= 400:
                logger.warning(
                    "TraceIQ server returned HTTP %s from %s: %s",
                    resp.status_code,
                    url,
                    resp.text[:200],
                )
    except Exception as exc:
        # Safe fallback: host RAG app must never fail if TraceIQ server is down
        logger.debug("TraceIQ HTTP export failed (safe fallback) for %s: %s", url, exc)


def export_trace_async(payload: Dict[str, Any]) -> Optional[Future]:
    """
    Non-blockingly submit a trace ingestion payload to {TRACEIQ_SERVER_URL}/traceiq/traces.
    Returns the Future if scheduled, or None if TRACEIQ_SERVER_URL is disabled/empty.
    """
    env_url = os.getenv("TRACEIQ_SERVER_URL")
    server_url = (env_url if env_url is not None else get_config().server_url).strip().rstrip("/")
    if not server_url:
        return None

    timeout = float(os.getenv("TRACEIQ_HTTP_TIMEOUT") or get_config().http_timeout)
    future = _HTTP_EXECUTOR.submit(_post_trace_http, payload, server_url, timeout)
    with _PENDING_LOCK:
        _PENDING_EXPORTS.add(future)
    future.add_done_callback(_on_export_done)
    return future


class RootSpanWrapper:
    """Wrapper around the root Langfuse/NoOp span to track step metrics, contexts, and cost."""

    def __init__(
        self,
        raw_obs: Any,
        trace_id: str,
        query: str,
        retrieval_query: Optional[str] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> None:
        self.raw_obs = raw_obs
        self.trace_id = trace_id
        self.query = query
        self.retrieval_query = retrieval_query or query
        self.session_id = session_id
        self.user_id = user_id
        self.created_at = datetime.now(timezone.utc).isoformat()
        self.answer: Optional[str] = None
        self.contexts: List[str] = []
        self.status = "success"
        self.error: Optional[str] = None
        self.total_latency_ms: float = 0.0
        self.step_latencies: Dict[str, float] = {}
        self.model: Optional[str] = None
        self.input_tokens: Optional[int] = None
        self.output_tokens: Optional[int] = None
        self.total_tokens: Optional[int] = None
        self.sources: List[Dict[str, Any]] = []
        self.metadata: Dict[str, Any] = {}
        self.cost_breakdown: Optional[CostBreakdown] = None

    @property
    def id(self) -> str:
        return getattr(self.raw_obs, "id", self.trace_id)

    @property
    def name(self) -> str:
        return getattr(self.raw_obs, "name", "rag-request")

    def record_step(self, step_name: str, latency_ms: float) -> None:
        self.step_latencies[step_name] = round(latency_ms, 2)

    def set_contexts(self, contexts: List[str]) -> None:
        if contexts:
            self.contexts = [str(c) for c in contexts]

    def set_tokens(self, tokens: Optional[Dict[str, int]]) -> None:
        if tokens:
            self.input_tokens = tokens.get("input")
            self.output_tokens = tokens.get("output")
            self.total_tokens = tokens.get("total") or (
                (self.input_tokens or 0) + (self.output_tokens or 0)
            )

    def set_model(self, model: Optional[str]) -> None:
        if model:
            self.model = model

    def update(self, *args: Any, **kwargs: Any) -> "RootSpanWrapper":
        """Capture output, tokens, model, contexts, and metadata on update."""
        if "output" in kwargs:
            out = kwargs["output"]
            if isinstance(out, dict) and "answer" in out:
                self.answer = str(out["answer"])
            elif isinstance(out, str):
                self.answer = out

        if "level" in kwargs and kwargs["level"] == "ERROR":
            self.status = "error"
            if "status_message" in kwargs:
                self.error = str(kwargs["status_message"])

        if "model" in kwargs and kwargs["model"]:
            self.set_model(str(kwargs["model"]))

        if "usage_details" in kwargs and kwargs["usage_details"]:
            self.set_tokens(kwargs["usage_details"])

        if "metadata" in kwargs and isinstance(kwargs["metadata"], dict):
            meta = kwargs["metadata"]
            if "total_latency_ms" in meta:
                self.total_latency_ms = float(meta["total_latency_ms"])
            if "retrieval_query" in meta:
                self.retrieval_query = str(meta["retrieval_query"])
            if "sources" in meta and isinstance(meta["sources"], list):
                self.sources = meta["sources"]
            if "contexts" in meta and isinstance(meta["contexts"], list):
                self.set_contexts(meta["contexts"])
            if "step_latencies" in meta and isinstance(meta["step_latencies"], dict):
                self.step_latencies.update(meta["step_latencies"])
            self.metadata.update(meta)

        if hasattr(self.raw_obs, "update"):
            self.raw_obs.update(*args, **kwargs)
        return self

    def end(self, *args: Any, **kwargs: Any) -> None:
        if hasattr(self.raw_obs, "end"):
            self.raw_obs.end(*args, **kwargs)


class ObservationWrapper:
    """Wrapper for child observations to propagate step latencies and contexts to root trace."""

    def __init__(
        self, raw_obs: Any, step_name: str, parent_root: Optional[RootSpanWrapper]
    ) -> None:
        self.raw_obs = raw_obs
        self.step_name = step_name
        self.parent_root = parent_root
        self.latency_ms: float = 0.0

    @property
    def id(self) -> str:
        return getattr(self.raw_obs, "id", "noop-obs-id")

    @property
    def name(self) -> str:
        return getattr(self.raw_obs, "name", self.step_name)

    def update(self, *args: Any, **kwargs: Any) -> "ObservationWrapper":
        if "metadata" in kwargs and isinstance(kwargs["metadata"], dict):
            meta = kwargs["metadata"]
            if "latency_ms" in meta:
                self.latency_ms = float(meta["latency_ms"])
                if self.parent_root:
                    self.parent_root.record_step(self.step_name, self.latency_ms)
            if "sources" in meta and self.parent_root and not self.parent_root.sources:
                self.parent_root.sources = meta["sources"]
            if "contexts" in meta and isinstance(meta["contexts"], list) and self.parent_root:
                self.parent_root.set_contexts(meta["contexts"])
            elif "chunks_preview" in meta and isinstance(meta["chunks_preview"], list) and self.parent_root and not self.parent_root.contexts:
                self.parent_root.set_contexts(meta["chunks_preview"])

        if "model" in kwargs and kwargs["model"] and self.parent_root:
            self.parent_root.set_model(str(kwargs["model"]))

        if "usage_details" in kwargs and kwargs["usage_details"] and self.parent_root:
            self.parent_root.set_tokens(kwargs["usage_details"])

        if hasattr(self.raw_obs, "update"):
            self.raw_obs.update(*args, **kwargs)
        return self

    def end(self, *args: Any, **kwargs: Any) -> None:
        if hasattr(self.raw_obs, "end"):
            self.raw_obs.end(*args, **kwargs)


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


def flush_traces(timeout: float = 3.0) -> None:
    """Flush pending HTTP telemetry exports and Langfuse traces."""
    with _PENDING_LOCK:
        pending = list(_PENDING_EXPORTS)
    if pending:
        try:
            wait(pending, timeout=timeout)
        except Exception as e:
            logger.debug("Error waiting for HTTP telemetry flush: %s", e)

    if not is_langfuse_enabled():
        return
    client = get_client()
    if hasattr(client, "flush"):
        try:
            client.flush()
        except Exception as e:
            logger.warning("Error during trace flush: %s", e)


def shutdown_tracing() -> None:
    """Flush pending exports and shutdown Langfuse exporter gracefully."""
    flush_traces()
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
    Automatically calculates cost and persists telemetry to storage.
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

    generated_trace_id = f"trace_{uuid.uuid4().hex[:16]}"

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
            raw_id = getattr(span, "trace_id", None) or getattr(span, "id", None)
            span_id = (
                generated_trace_id
                if not raw_id or str(raw_id).startswith("noop-")
                else str(raw_id)
            )
            root_wrapper = RootSpanWrapper(
                raw_obs=span,
                trace_id=span_id,
                query=query,
                retrieval_query=retrieval_query,
                session_id=session_id,
                user_id=user_id,
            )
            token = _CURRENT_ROOT_SPAN.set(root_wrapper)
            try:
                yield root_wrapper
            except Exception as e:
                root_wrapper.status = "error"
                root_wrapper.error = str(e)
                total_latency_ms = (time.perf_counter() - start_time) * 1000
                root_wrapper.total_latency_ms = round(total_latency_ms, 2)
                span.update(
                    level="ERROR",
                    status_message=str(e),
                    metadata={
                        "total_latency_ms": root_wrapper.total_latency_ms,
                        "error": str(e),
                        "error_type": type(e).__name__,
                    },
                )
                raise
            finally:
                if root_wrapper.total_latency_ms <= 0:
                    root_wrapper.total_latency_ms = round((time.perf_counter() - start_time) * 1000, 2)

                # 1. Calculate per-request costs for Langfuse span enrichment
                cost = calculate_request_cost(
                    model=root_wrapper.model,
                    input_tokens=root_wrapper.input_tokens,
                    output_tokens=root_wrapper.output_tokens,
                    latency_ms=root_wrapper.total_latency_ms,
                )
                root_wrapper.cost_breakdown = cost

                # 2. Attach cost metadata to Langfuse span
                try:
                    span.update(
                        metadata={
                            "total_cost_usd": cost.total_cost_usd,
                            "input_cost_usd": cost.input_cost_usd,
                            "output_cost_usd": cost.output_cost_usd,
                            "compute_cost_usd": cost.compute_cost_usd,
                            "step_latencies": root_wrapper.step_latencies,
                        }
                    )
                except Exception as ex:
                    logger.debug("Failed attaching cost metadata to span: %s", ex)

                # 3. Export telemetry asynchronously via HTTP to standalone TraceIQ server
                try:
                    payload = {
                        "project_name": get_config().project_name,
                        "trace_id": root_wrapper.trace_id,
                        "created_at": root_wrapper.created_at,
                        "session_id": root_wrapper.session_id,
                        "user_id": root_wrapper.user_id,
                        "query": root_wrapper.query,
                        "retrieval_query": root_wrapper.retrieval_query,
                        "answer": root_wrapper.answer,
                        "contexts": root_wrapper.contexts,
                        "model": root_wrapper.model,
                        "status": root_wrapper.status,
                        "error": root_wrapper.error,
                        "total_latency_ms": root_wrapper.total_latency_ms,
                        "step_latencies": root_wrapper.step_latencies,
                        "input_tokens": root_wrapper.input_tokens,
                        "output_tokens": root_wrapper.output_tokens,
                        "total_tokens": root_wrapper.total_tokens,
                        "sources": root_wrapper.sources,
                        "metadata": root_wrapper.metadata,
                    }
                    export_trace_async(payload)
                except Exception as err:
                    logger.debug("Failed scheduling HTTP trace export: %s", err)

                _CURRENT_ROOT_SPAN.reset(token)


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
    root_span = _CURRENT_ROOT_SPAN.get()

    init_metadata = {"query": query}
    if metadata:
        init_metadata.update(metadata)

    with client.start_as_current_observation(
        name=name,
        as_type="span",
        input={"query": query},
        metadata=init_metadata,
    ) as span:
        obs_wrapper = ObservationWrapper(span, name, root_span)
        try:
            yield obs_wrapper
        except Exception as e:
            latency_ms = (time.perf_counter() - start_time) * 1000
            obs_wrapper.latency_ms = round(latency_ms, 2)
            if root_span:
                root_span.record_step(name, obs_wrapper.latency_ms)
            span.update(
                level="ERROR",
                status_message=str(e),
                metadata={
                    "latency_ms": obs_wrapper.latency_ms,
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            raise
        finally:
            if obs_wrapper.latency_ms <= 0:
                obs_wrapper.latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
                if root_span:
                    root_span.record_step(name, obs_wrapper.latency_ms)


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
    root_span = _CURRENT_ROOT_SPAN.get()
    if root_span and model:
        root_span.set_model(model)

    context_str = ""
    if docs:
        doc_texts = [getattr(d, "page_content", str(d)) for d in docs]
        context_str = "\n\n".join(doc_texts)
        if root_span:
            root_span.set_contexts(doc_texts)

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
        obs_wrapper = ObservationWrapper(gen_obs, name, root_span)
        try:
            yield obs_wrapper
        except Exception as e:
            latency_ms = (time.perf_counter() - start_time) * 1000
            obs_wrapper.latency_ms = round(latency_ms, 2)
            if root_span:
                root_span.record_step(name, obs_wrapper.latency_ms)
            gen_obs.update(
                level="ERROR",
                status_message=str(e),
                metadata={
                    "latency_ms": obs_wrapper.latency_ms,
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
            )
            raise
        finally:
            if obs_wrapper.latency_ms <= 0:
                obs_wrapper.latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
                if root_span:
                    root_span.record_step(name, obs_wrapper.latency_ms)
