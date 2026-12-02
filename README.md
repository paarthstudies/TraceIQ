# TraceIQ

**TraceIQ** is a decoupled observability, cost-tracking, RAG quality evaluation, and CI/CD regression gating platform. It runs as a standalone FastAPI service (`port 8001`) paired with a dark-mode React + Vite + Tailwind CSS console (`port 5173`), ingesting telemetry over HTTP from any RAG application (such as `./PDF qna Assistant/` on `port 8000`) and optionally exporting OpenTelemetry spans to Langfuse.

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
- **Phase 4 — Regression Testing & CI/CD Gates (`traceiq/regression/`, `scripts/ci_gate.py`)**:
  - Golden dataset & named baseline snapshots (`datasets/golden_rag.json` + SQLite persistence).
  - Automated root-cause attribution explaining failures (`retrieval_drop`, `generation_hallucination`, `relevancy_drop`, `deterministic_failure`, `latency_spike` with component bottleneck, `cost_spike`).
  - CLI gate (`scripts/ci_gate.py`) exiting `0` (PASS) or `1` (FAIL), wired into `.github/workflows/traceiq-regression.yml`.
- **Web Console (`frontend/`)**:
  - Dark obsidian-violet React + Vite + Tailwind CSS UI featuring KPI sparklines, segmented AI Confidence radial gauge, span waterfall trace inspector, latency/cost analytics, and quality/regression diagnostics.

---

## Project Structure

```text
Trace IQ/
├── traceiq/
│   ├── __init__.py
│   ├── config.py             # Env discovery & configuration
│   ├── schemas.py            # Pydantic schemas for traces, metrics, evals & regression
│   ├── pricing.py            # Configurable token & compute cost engine
│   ├── model_pricing.json    # Default model rates (USD per 1M tokens)
│   ├── storage.py            # SQLite persistence (traces, evals, baselines, regression_runs)
│   ├── metrics.py            # Windowed percentiles & cost analytics
│   ├── tracing.py            # Langfuse wrappers & async HTTP exporter
│   ├── router.py             # FastAPI /traceiq/* analytics, eval & regression endpoints
│   ├── server.py             # Standalone TraceIQ FastAPI server (:8001)
│   ├── evals/                # Phase 3 deterministic + RAGAS evaluation engine
│   └── regression/           # Phase 4 baseline store & root-cause regression engine
├── frontend/                 # React + Vite + Tailwind CSS dashboard (:5173)
├── PDF qna Assistant/        # Sample RAG application (:8000)
├── datasets/
│   └── golden_rag.json       # Golden test set for regression gating
├── scripts/
│   ├── smoke_trace.py        # Phase 1 tracing smoke test
│   ├── verify_phase2.py      # Phase 2 standalone server, latency & cost tests
│   ├── verify_phase3.py      # Phase 3 deterministic, RAGAS & quality API tests
│   ├── verify_phase4.py      # Phase 4 regression, root-cause & CI gate tests
│   └── ci_gate.py            # CI/CD regression gate CLI (exit 0 / 1)
├── .github/workflows/
│   └── traceiq-regression.yml
├── requirements.txt
└── README.md
```

---

## Setup & Installation (Windows PowerShell)

### 1. Python Backend & TraceIQ Service

```powershell
Set-Location -Path "C:\projects\Trace IQ"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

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

### 2. React Frontend Dashboard

```powershell
Set-Location -Path "C:\projects\Trace IQ\frontend"
Copy-Item .env.example .env -ErrorAction SilentlyContinue
npm install
```

`frontend/.env` defaults to:
```env
VITE_TRACEIQ_API_URL=http://127.0.0.1:8001
```

---

## Running All Services Side-by-Side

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

**Terminal 3 — Start TraceIQ Web Dashboard (`port 5173`):**
```powershell
Set-Location -Path "C:\projects\Trace IQ\frontend"
npm run dev
```
- Web Console: `http://127.0.0.1:5173`

---

## TraceIQ API Endpoints (`:8001`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/traceiq/health` | Service health, storage backend, total traces, evals & regression runs |
| `POST` | `/traceiq/traces` | Ingest a trace payload, calculate cost, and persist to SQLite |
| `GET` | `/traceiq/traces/recent?limit=20` | List recent persisted traces |
| `GET` | `/traceiq/metrics/latency?window=24h` | Overall & per-component `p50`/`p95`/`p99` latency + slowest requests |
| `GET` | `/traceiq/metrics/cost?window=24h` | Cost totals, token usage, model/session breakdowns, and budget alert |
| `POST` | `/traceiq/eval/run` | Run deterministic & RAGAS evaluations on a `trace_id` or inline payload |
| `GET` | `/traceiq/metrics/quality?window=24h` | Deterministic pass rates, RAGAS averages, and hallucination rate |
| `POST` | `/traceiq/regression/baseline` | Create and persist a named baseline snapshot from a golden dataset |
| `POST` | `/traceiq/regression/run` | Run regression checks against a baseline with root-cause attribution |
| `GET` | `/traceiq/regression/runs` | List recent persisted regression test runs |

---

## Verification & CI Gate Scripts

```powershell
Set-Location -Path "C:\projects\Trace IQ"
.\.venv\Scripts\python.exe scripts/smoke_trace.py
.\.venv\Scripts\python.exe scripts/verify_phase2.py
.\.venv\Scripts\python.exe scripts/verify_phase3.py
.\.venv\Scripts\python.exe scripts/verify_phase4.py
```

Run the CI/CD regression gate against a live RAG endpoint:
```powershell
.\.venv\Scripts\python.exe scripts/ci_gate.py `
  --baseline main `
  --dataset datasets/golden_rag.json `
  --target-url "http://127.0.0.1:8000" `
  --server-url "http://127.0.0.1:8001" `
  --create-baseline-if-missing
```
