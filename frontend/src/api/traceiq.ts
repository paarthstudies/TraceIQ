export type TimeWindow = "1h" | "24h" | "7d" | "all";

export const TRACEIQ_API_URL =
  (import.meta.env.VITE_TRACEIQ_API_URL as string | undefined)?.replace(/\/+$/, "") ||
  "http://127.0.0.1:8001";

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  storage: string;
  total_traces: number;
  total_evals?: number;
  total_regression_runs?: number;
}

export interface LatencyPercentiles {
  p50: number;
  p95: number;
  p99: number;
  avg: number;
  min: number;
  max: number;
  sample_count: number;
}

export interface SlowestRequestItem {
  trace_id: string;
  created_at: string;
  query: string;
  model?: string | null;
  status: string;
  total_latency_ms: number;
  step_latencies: Record<string, number>;
}

export interface LatencyMetricsResponse {
  window: string;
  sample_count: number;
  overall: LatencyPercentiles;
  by_component: Record<string, LatencyPercentiles>;
  top_slowest: SlowestRequestItem[];
}

export interface DailyCostPoint {
  date: string;
  cost_usd: number;
  requests: number;
  total_tokens: number;
}

export interface ModelCostStats {
  cost_usd: number;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  avg_cost_per_request: number;
}

export interface SessionCostStats {
  cost_usd: number;
  requests: number;
  total_tokens: number;
}

export interface ExpensiveRequestItem {
  trace_id: string;
  created_at: string;
  query: string;
  model?: string | null;
  total_cost_usd: number;
  total_tokens: number;
  total_latency_ms: number;
}

export interface CostMetricsResponse {
  window: string;
  total_requests: number;
  total_cost_usd: number;
  avg_cost_per_request: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  cost_by_model: Record<string, ModelCostStats>;
  cost_by_session: Record<string, SessionCostStats>;
  daily_cost_trend: DailyCostPoint[];
  most_expensive_requests: ExpensiveRequestItem[];
  daily_budget_usd: number;
  current_daily_spend_usd: number;
  budget_alert: boolean;
}

export interface SourceCitation {
  file: string;
  page?: number | null;
}

export interface RAGTraceRecord {
  trace_id: string;
  created_at: string;
  project_name: string;
  session_id?: string | null;
  user_id?: string | null;
  query: string;
  retrieval_query?: string | null;
  answer?: string | null;
  contexts: string[];
  status: string;
  error?: string | null;
  total_latency_ms: number;
  step_latencies: Record<string, number>;
  input_tokens?: number | null;
  output_tokens?: number | null;
  total_tokens?: number | null;
  input_cost_usd: number;
  output_cost_usd: number;
  total_cost_usd: number;
  model?: string | null;
  sources: SourceCitation[];
  metadata?: Record<string, unknown>;
}

export interface DeterministicCheckResult {
  check_name: string;
  passed: boolean;
  skipped: boolean;
  score?: number | null;
  details?: string | null;
}

export interface EvalRecord {
  eval_id: string;
  trace_id?: string | null;
  created_at: string;
  project_name: string;
  query: string;
  answer?: string | null;
  contexts: string[];
  ground_truth?: string | null;
  deterministic_passed: boolean;
  deterministic_pass_rate: number;
  deterministic_checks: Record<string, DeterministicCheckResult>;
  faithfulness?: number | null;
  answer_relevancy?: number | null;
  context_precision?: number | null;
  context_recall?: number | null;
  hallucination?: number | null;
  ragas_status: string;
  ragas_errors: Record<string, string>;
  eval_latency_ms: number;
}

export interface EvalRunRequest {
  trace_id?: string;
  project_name?: string;
  query?: string;
  answer?: string;
  contexts?: string[];
  ground_truth?: string;
  run_deterministic?: boolean;
  run_ragas?: boolean;
  require_citations?: boolean;
}

export interface QualityMetricsResponse {
  window: string;
  total_evals: number;
  deterministic_pass_rate: number;
  check_pass_rates: Record<string, number>;
  avg_faithfulness?: number | null;
  avg_answer_relevancy?: number | null;
  avg_context_precision?: number | null;
  avg_context_recall?: number | null;
  avg_hallucination?: number | null;
  hallucination_rate?: number | null;
  lowest_faithfulness_traces: Array<{
    eval_id: string;
    trace_id?: string | null;
    created_at: string;
    query: string;
    faithfulness?: number | null;
    hallucination?: number | null;
    deterministic_passed: boolean;
  }>;
  recent_evals: Array<{
    eval_id: string;
    trace_id?: string | null;
    created_at: string;
    query: string;
    deterministic_passed: boolean;
    faithfulness?: number | null;
    answer_relevancy?: number | null;
    context_precision?: number | null;
    context_recall?: number | null;
    hallucination?: number | null;
    ragas_status: string;
  }>;
}

export interface RegressionThresholds {
  min_faithfulness?: number | null;
  min_relevancy?: number | null;
  max_quality_drop: number;
  max_p95_latency_ms?: number | null;
  max_cost_usd?: number | null;
  min_deterministic_pass_rate: number;
}

export interface RootCauseFinding {
  category: string;
  severity: string;
  metric: string;
  baseline_value?: number | null;
  candidate_value?: number | null;
  delta?: number | null;
  affected_cases: string[];
  explanation: string;
}

export interface RegressionRunResult {
  run_id: string;
  created_at: string;
  baseline_name: string;
  project_name: string;
  passed: boolean;
  summary_metrics: Record<string, unknown>;
  baseline_metrics: Record<string, unknown>;
  deltas: Record<string, number | null>;
  thresholds: RegressionThresholds;
  root_causes: RootCauseFinding[];
  item_comparisons: Array<Record<string, unknown>>;
}

async function apiGet<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const url = new URL(`${TRACEIQ_API_URL}${path}`);
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== "all-projects") {
        url.searchParams.set(k, String(v));
      }
    });
  }
  const res = await fetch(url.toString(), {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}: ${text || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${TRACEIQ_API_URL}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}: ${text || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export const fetchHealth = (): Promise<HealthResponse> => apiGet<HealthResponse>("/traceiq/health");

export const fetchLatencyMetrics = (
  window: TimeWindow,
  projectName?: string
): Promise<LatencyMetricsResponse> =>
  apiGet<LatencyMetricsResponse>("/traceiq/metrics/latency", {
    window,
    project_name: projectName,
  });

export const fetchCostMetrics = (
  window: TimeWindow,
  projectName?: string
): Promise<CostMetricsResponse> =>
  apiGet<CostMetricsResponse>("/traceiq/metrics/cost", {
    window,
    project_name: projectName,
  });

export const fetchRecentTraces = (
  limit = 50,
  projectName?: string
): Promise<RAGTraceRecord[]> =>
  apiGet<RAGTraceRecord[]>("/traceiq/traces/recent", {
    limit,
    project_name: projectName,
  });

export const fetchQualityMetrics = (
  window: TimeWindow,
  projectName?: string
): Promise<QualityMetricsResponse> =>
  apiGet<QualityMetricsResponse>("/traceiq/metrics/quality", {
    window,
    project_name: projectName,
  });

export const runEvaluation = (payload: EvalRunRequest): Promise<EvalRecord> =>
  apiPost<EvalRecord>("/traceiq/eval/run", payload);

export const fetchRegressionRuns = (limit = 20): Promise<RegressionRunResult[]> =>
  apiGet<RegressionRunResult[]>("/traceiq/regression/runs", { limit });

export function formatMs(val?: number | null): string {
  if (val === undefined || val === null || Number.isNaN(val)) return "—";
  if (val >= 1000) return `${(val / 1000).toFixed(2)}s`;
  return `${Math.round(val)} ms`;
}

export function formatUsd(val?: number | null): string {
  if (val === undefined || val === null || Number.isNaN(val)) return "—";
  if (val === 0) return "$0.00";
  if (val < 0.01) return `$${val.toFixed(6)}`;
  return `$${val.toFixed(4)}`;
}

export function formatPct(val?: number | null): string {
  if (val === undefined || val === null || Number.isNaN(val)) return "N/A";
  return `${(val * 100).toFixed(1)}%`;
}

export function formatTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
