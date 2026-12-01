# TraceIQ

**TraceIQ** is a decoupled observability, cost-tracking, and RAG quality evaluation platform. It runs as a standalone FastAPI service (`port 8001`) that ingests telemetry over HTTP from any RAG application (such as the sample app in `./PDF qna Assistant/` on `port 8000`) and optionally exports OpenTelemetry spans to Langfuse.

---

## Architecture

- **Phase 1 — End-to-End Tracing (`traceiq/tracing.py`)**:
  - Context managers (`trace_rag_request`, `trace_retrieval`, `trace_generation`) wrapping Langfuse SDK v4 (`get_client()`, `start_as_current_observation()`, `propagate_attributes()`, `flush()`) with a zero-overhead no-op fallback when Langfuse keys are unset.
  - Non-blocking background HTTP exporter sending completed traces to `POST {TRACEIQ_SERVER_URL}/traceiq/traces` with safe fallback if the TraceIQ server is offline.
- **Phase 2 — Latency Monitoring & Cost Tracking (`traceiq/pricing.py`, `storage.py`, `metrics.py`)**:
  - Configurable model pricing engine (`traceiq/model_pricing.json`) supporting Gemini, OpenAI, and local Ollama compute TCO.
  - SQLite persistence (`./traceiq_data/traceiq.db`, overridable via `TRACEIQ_DATABASE_URL`).
  - Exact windowed percentiles (`p50`, `p95`, `p99`, `avg`, `min`, `max`) over raw samples, component latency breakdowns, cost trends, and `TRACEIQ_DAILY_BUDGET_USD` budget alerts.
- **Phase 3 — RAG Quality Evaluation (`traceiq/evals/`)**:
  - **Deterministic Checks (`deterministic.py`)**: Fast rule checks for non-empty answers, required citations, valid JSON, ground-truth match, and required keywords.
  - **RAGAS Semantic Evals (`ragas_eval.py`)**: Scores **Faithfulness**, **Answer Relevancy**, **Context Precision**, **Context Recall**, and **Hallucination** (`1 - Faithfulness`) via `ragas` 0.4+, gracefully skipping metrics when optional `contexts`, `ground_truth`, or LLM API keys are missing.

---

## Project Structure

```text
Trace IQ/
├── traceiq/
│   ├── __init__.py
│   ├── config.py             # Env discovery & configuration
│   ├── schemas.py            # Pydantic schemas for traces, metrics, and evals
│   ├── pricing.py            # Configurable token & compute cost engine
│   ├── model_pricing.json    # Default model rates (USD per 1M tokens)
│   ├── storage.py            # SQLite persistence (traces & evals tables)
│   ├── metrics.py            # Windowed percentiles & cost analytics
│   ├── tracing.py            # Langfuse wrappers & async HTTP exporter
│   ├── router.py             # FastAPI /traceiq/* analytics & eval endpoints
│   ├── server.py             # Standalone TraceIQ FastAPI server (:8001)
│   └── evals/
│       ├── __init__.py
│       ├── deterministic.py  # Rule-based quality checks
│       ├── ragas_eval.py     # RAGAS semantic evaluation
│       └── engine.py         # Eval orchestration & quality metrics aggregation
├── PDF qna Assistant/        # Sample RAG application (:8000)
├── scripts/
│   ├── smoke_trace.py        # Phase 1 tracing smoke test
│   ├── verify_phase2.py      # Phase 2 standalone server, latency & cost tests
│   └── verify_phase3.py      # Phase 3 deterministic, RAGAS & quality API tests
├── requirements.txt
└── README.md
```

---

## Setup & Installation (Windows PowerShell)

```powershell
Set-Location -Path "C:\projects\Trace IQ"
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Environment Variables (`.env`)

Create a `.env` file in `C:\projects\Trace IQ\.env` (or `C:\projects\Trace IQ\PDF qna Assistant\.env`):

```env
# LLM Provider (used by PDF Q&A Assistant and RAGAS semantic evals)
GEMINI_API_KEY=your-gemini-api-key

# Optional: Langfuse Observability (falls back to safe no-op if omitted)
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com

# Optional: TraceIQ Standalone Server & Budgets
TRACEIQ_SERVER_URL=http://127.0.0.1:8001
TRACEIQ_DAILY_BUDGET_USD=10.0
TRACEIQ_EVAL_MODEL=gemini-2.5-flash
```

---

## Running Side-by-Side

**Terminal 1 — Start TraceIQ Observability & Eval API (`port 8001`):**
```powershell
Set-Location -Path "C:\projects\Trace IQ"
.\.venv\Scripts\python.exe -m uvicorn traceiq.server:app --reload --port 8001
```
- Swagger UI: `http://127.0.0.1:8001/docs`

**Terminal 2 — Start PDF Q&A RAG API (`port 8000`):**
```powershell
Set-Location -Path "C:\projects\Trace IQ\PDF qna Assistant\backend"
..\..\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```
- Swagger UI: `http://127.0.0.1:8000/docs`

---

## TraceIQ API Endpoints (`:8001`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/traceiq/health` | Service health, storage backend, total traces & evals count |
| `POST` | `/traceiq/traces` | Ingest a trace payload, calculate cost, and persist to SQLite |
| `GET` | `/traceiq/traces/recent?limit=20` | List recent persisted traces |
| `GET` | `/traceiq/metrics/latency?window=24h` | Overall & per-component `p50`/`p95`/`p99` latency + slowest requests |
| `GET` | `/traceiq/metrics/cost?window=24h` | Cost totals, token usage, model/session breakdowns, and budget alert |
| `POST` | `/traceiq/eval/run` | Run deterministic & RAGAS evaluations on a `trace_id` or inline payload |
| `GET` | `/traceiq/metrics/quality?window=24h` | Deterministic pass rates, RAGAS averages, and hallucination rate |

---

## Verification Scripts

```powershell
Set-Location -Path "C:\projects\Trace IQ"
.\.venv\Scripts\python.exe scripts/smoke_trace.py
.\.venv\Scripts\python.exe scripts/verify_phase2.py
.\.venv\Scripts\python.exe scripts/verify_phase3.py
```
