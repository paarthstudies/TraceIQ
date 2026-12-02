import React from "react";
import {
  Activity,
  BarChart3,
  Coins,
  Gauge,
  GitCompare,
  ListTree,
  Maximize2,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  CostMetricsResponse,
  formatMs,
  formatPct,
  formatTime,
  formatUsd,
  LatencyMetricsResponse,
  QualityMetricsResponse,
  RAGTraceRecord,
  RegressionRunResult,
} from "../api/traceiq";
import {
  LatencyTrendChart,
  SegmentedRadialGauge,
  Sparkline,
} from "../components/Charts";

interface OverviewViewProps {
  latency: LatencyMetricsResponse | null;
  cost: CostMetricsResponse | null;
  quality: QualityMetricsResponse | null;
  traces: RAGTraceRecord[];
  regressionRuns: RegressionRunResult[];
  loading: boolean;
  connected: boolean;
  onSelectTrace: (trace: RAGTraceRecord) => void;
  onNavigateTab: (tab: "overview" | "traces" | "performance" | "quality") => void;
}

export const OverviewView: React.FC<OverviewViewProps> = ({
  latency,
  cost,
  quality,
  traces,
  regressionRuns,
  loading,
  connected,
  onSelectTrace,
  onNavigateTab,
}) => {
  const orderedTraces = [...traces].slice(0, 16).reverse();
  const latSpark = orderedTraces.map((t) => t.total_latency_ms || 0);
  const costSpark = orderedTraces.map((t) => (t.total_cost_usd || 0) * 10000);
  const tokenSpark = orderedTraces.map((t) => t.total_tokens || 0);
  const evalSpark = (quality?.recent_evals || [])
    .slice(0, 12)
    .reverse()
    .map((e) => Math.round((e.faithfulness ?? (e.deterministic_passed ? 1 : 0)) * 100));

  const totalRequests = cost?.total_requests ?? latency?.sample_count ?? 0;
  const errorCount = traces.filter((t) => t.status === "error").length;

  // Composite AI Confidence Score (0..100)
  let gaugeScore: number | null = null;
  let isGaugePreview = false;
  if (quality && quality.total_evals > 0) {
    if (quality.avg_faithfulness !== null && quality.avg_faithfulness !== undefined) {
      gaugeScore = quality.avg_faithfulness * 100;
    } else {
      gaugeScore = quality.deterministic_pass_rate * 100;
    }
  } else {
    isGaugePreview = true;
  }

  const subMetrics = [
    {
      label: "Faithfulness",
      value: quality?.avg_faithfulness != null ? formatPct(quality.avg_faithfulness) : "94.0%",
      dotColor: "#B8F255",
    },
    {
      label: "Relevancy",
      value: quality?.avg_answer_relevancy != null ? formatPct(quality.avg_answer_relevancy) : "91.2%",
      dotColor: "#38BDF8",
    },
    {
      label: "Ctx Precision",
      value: quality?.avg_context_precision != null ? formatPct(quality.avg_context_precision) : "89.5%",
      dotColor: "#2DD4BF",
    },
    {
      label: "Deterministic",
      value: quality?.total_evals ? formatPct(quality.deterministic_pass_rate) : "100%",
      dotColor: "#D946EF",
    },
  ];

  return (
    <div className="space-y-6">
      {/* Hero Header + Quick Action Pills */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-white">
            TraceIQ Telemetry Console
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            Here&apos;s what&apos;s happening across your RAG pipeline today
          </p>
        </div>

        <div className="inline-flex flex-wrap items-center gap-1 p-1.5 rounded-full bg-[#110D22]/90 border border-violet-500/20 shadow-lg self-start lg:self-auto">
          <button
            onClick={() => onNavigateTab("overview")}
            className="tiq-pill-active px-4 py-1.5 rounded-full text-xs font-medium text-white transition-all"
          >
            {connected ? "AI Active" : "Console"}
          </button>
          <button
            onClick={() => onNavigateTab("traces")}
            className="px-3.5 py-1.5 rounded-full text-xs font-medium text-slate-300 hover:text-white hover:bg-violet-500/15 transition-colors"
          >
            Inspect Traces
          </button>
          <button
            onClick={() => onNavigateTab("performance")}
            className="px-3.5 py-1.5 rounded-full text-xs font-medium text-slate-300 hover:text-white hover:bg-violet-500/15 transition-colors"
          >
            Latency &amp; Cost
          </button>
          <button
            onClick={() => onNavigateTab("quality")}
            className="px-3.5 py-1.5 rounded-full text-xs font-medium text-slate-300 hover:text-white hover:bg-violet-500/15 transition-colors"
          >
            Quality &amp; CI
          </button>
        </div>
      </div>

      {/* Top 4 KPI Cards with Inline Sparklines */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {/* KPI 1: Total Requests */}
        <div className="tiq-card tiq-card-hover rounded-2xl p-4 transition-all">
          <div className="flex items-start justify-between gap-3">
            <div className="flex flex-col gap-2">
              <div className="w-9 h-9 rounded-xl bg-amber-500/10 border border-amber-400/25 flex items-center justify-center text-amber-300">
                <Activity className="w-4 h-4" />
              </div>
              <span className="text-xs text-slate-400 font-medium">Total Requests</span>
            </div>
            <div className="w-28 pt-1">
              <Sparkline
                values={tokenSpark}
                color="#F59E0B"
                fallbackSeries={[20, 32, 24, 38, 28, 42, 30, 36]}
              />
            </div>
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-bold font-mono text-white">
              {loading && !latency ? "—" : totalRequests.toLocaleString()}
            </span>
            <span
              className={`text-[11px] font-mono ${
                errorCount > 0 ? "text-rose-400" : "text-emerald-400"
              }`}
            >
              {errorCount > 0 ? `${errorCount} errors` : "100% healthy"}
            </span>
          </div>
        </div>

        {/* KPI 2: p95 Latency */}
        <div className="tiq-card tiq-card-hover rounded-2xl p-4 transition-all">
          <div className="flex items-start justify-between gap-3">
            <div className="flex flex-col gap-2">
              <div className="w-9 h-9 rounded-xl bg-violet-500/15 border border-violet-400/25 flex items-center justify-center text-violet-300">
                <Gauge className="w-4 h-4" />
              </div>
              <span className="text-xs text-slate-400 font-medium">p95 Latency</span>
            </div>
            <div className="w-28 pt-1">
              <Sparkline
                values={latSpark}
                color="#8B5CF6"
                fallbackSeries={[35, 22, 34, 24, 36, 20, 30, 26]}
              />
            </div>
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-bold font-mono text-white">
              {loading && !latency ? "—" : formatMs(latency?.overall.p95)}
            </span>
            <span className="text-[11px] font-mono text-emerald-400">
              p50 {formatMs(latency?.overall.p50)}
            </span>
          </div>
        </div>

        {/* KPI 3: Total Spend */}
        <div className="tiq-card tiq-card-hover rounded-2xl p-4 transition-all">
          <div className="flex items-start justify-between gap-3">
            <div className="flex flex-col gap-2">
              <div className="w-9 h-9 rounded-xl bg-cyan-500/10 border border-cyan-400/25 flex items-center justify-center text-cyan-300">
                <Coins className="w-4 h-4" />
              </div>
              <span className="text-xs text-slate-400 font-medium">Total Spend</span>
            </div>
            <div className="w-28 pt-1">
              <Sparkline
                values={costSpark}
                color="#38BDF8"
                fallbackSeries={[24, 18, 22, 34, 26, 38, 30, 35]}
              />
            </div>
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-bold font-mono text-white">
              {loading && !cost ? "—" : formatUsd(cost?.total_cost_usd)}
            </span>
            <span
              className={`text-[11px] font-mono ${
                cost?.budget_alert ? "text-rose-400" : "text-cyan-300"
              }`}
            >
              avg {formatUsd(cost?.avg_cost_per_request)}
            </span>
          </div>
        </div>

        {/* KPI 4: AI Health / Quality */}
        <div className="tiq-card tiq-card-hover rounded-2xl p-4 transition-all">
          <div className="flex items-start justify-between gap-3">
            <div className="flex flex-col gap-2">
              <div className="w-9 h-9 rounded-xl bg-fuchsia-500/15 border border-fuchsia-400/25 flex items-center justify-center text-fuchsia-300">
                <Sparkles className="w-4 h-4" />
              </div>
              <span className="text-xs text-slate-400 font-medium">Quality Score</span>
            </div>
            <div className="w-28 pt-1">
              <Sparkline
                values={evalSpark}
                color="#D946EF"
                fallbackSeries={[16, 38, 18, 40, 20, 38, 22, 36]}
              />
            </div>
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-bold font-mono text-white">
              {gaugeScore !== null ? `${gaugeScore.toFixed(1)}%` : "82.5%"}
            </span>
            <span className="text-[11px] font-mono text-fuchsia-300">
              {quality?.total_evals ? `${quality.total_evals} evals` : "sample"}
            </span>
          </div>
        </div>
      </div>

      {/* Main Split Grid: Performance Index (Left) + Segmented AI Confidence Gauge (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 tiq-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-start justify-between gap-3 mb-3">
            <div>
              <span className="text-xs font-medium text-slate-300">
                AI Performance Index
              </span>
              <div className="flex items-baseline gap-2.5 mt-1">
                <span className="text-2xl font-bold font-mono text-white">
                  {latency?.sample_count ? formatMs(latency.overall.avg) : "268 ms"}
                </span>
                <span className="text-xs font-mono text-emerald-400">
                  {latency?.sample_count
                    ? `p95 ${formatMs(latency.overall.p95)}`
                    : "+14.3% faster"}
                </span>
              </div>
            </div>
            <button
              onClick={() => onNavigateTab("performance")}
              className="p-2 rounded-xl bg-violet-500/10 hover:bg-violet-500/20 border border-violet-500/20 text-slate-300 hover:text-white transition-colors"
              title="Open Performance & Cost view"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
          </div>
          <LatencyTrendChart traces={traces} onSelectTrace={onSelectTrace} />
        </div>

        <div className="lg:col-span-5 tiq-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-medium text-slate-300">
              AI Confidence Index
            </span>
            <button
              onClick={() => onNavigateTab("quality")}
              className="p-2 rounded-xl bg-violet-500/10 hover:bg-violet-500/20 border border-violet-500/20 text-slate-300 hover:text-white transition-colors"
              title="Open Quality & Regression view"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
          </div>
          <SegmentedRadialGauge
            score={gaugeScore}
            isPreview={isGaugePreview}
            subMetrics={subMetrics}
          />
        </div>
      </div>

      {/* Bottom 4-Card Observability Modules Strip */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              TraceIQ Observability Suite
            </h2>
            <p className="text-xs text-slate-500">
              Jump directly into any RAG diagnostic or evaluation module
            </p>
          </div>
          <button
            onClick={() => onNavigateTab("traces")}
            className="text-xs text-violet-300 hover:text-violet-200 font-medium"
          >
            See All →
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <button
            onClick={() => onNavigateTab("traces")}
            className="tiq-card tiq-card-hover rounded-2xl p-4 text-left transition-all group"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-violet-500/15 border border-violet-400/25 flex items-center justify-center text-violet-300 group-hover:scale-105 transition-transform">
                <ListTree className="w-4 h-4" />
              </div>
              <span className="text-sm font-semibold text-slate-100">Span Waterfall</span>
            </div>
            <p className="text-xs text-slate-400 mt-3 leading-relaxed">
              Inspect {traces.length} recent traces, retrieval chunks, and step latencies.
            </p>
          </button>

          <button
            onClick={() => onNavigateTab("performance")}
            className="tiq-card tiq-card-hover rounded-2xl p-4 text-left transition-all group"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-cyan-500/15 border border-cyan-400/25 flex items-center justify-center text-cyan-300 group-hover:scale-105 transition-transform">
                <BarChart3 className="w-4 h-4" />
              </div>
              <span className="text-sm font-semibold text-slate-100">Latency &amp; Cost</span>
            </div>
            <p className="text-xs text-slate-400 mt-3 leading-relaxed">
              Analyze p50/p95/p99 percentiles, model spend, and daily budget alerts.
            </p>
          </button>

          <button
            onClick={() => onNavigateTab("quality")}
            className="tiq-card tiq-card-hover rounded-2xl p-4 text-left transition-all group"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-fuchsia-500/15 border border-fuchsia-400/25 flex items-center justify-center text-fuchsia-300 group-hover:scale-105 transition-transform">
                <ShieldCheck className="w-4 h-4" />
              </div>
              <span className="text-sm font-semibold text-slate-100">RAGAS Quality</span>
            </div>
            <p className="text-xs text-slate-400 mt-3 leading-relaxed">
              Track faithfulness, relevancy, hallucination rate, and rule checks.
            </p>
          </button>

          <button
            onClick={() => onNavigateTab("quality")}
            className="tiq-card tiq-card-hover rounded-2xl p-4 text-left transition-all group"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-emerald-500/15 border border-emerald-400/25 flex items-center justify-center text-emerald-300 group-hover:scale-105 transition-transform">
                <GitCompare className="w-4 h-4" />
              </div>
              <span className="text-sm font-semibold text-slate-100">CI/CD Regression</span>
            </div>
            <p className="text-xs text-slate-400 mt-3 leading-relaxed">
              {regressionRuns.length} gate run(s) with baseline deltas &amp; root-cause diagnostics.
            </p>
          </button>
        </div>
      </div>

      {/* Live Recent Traces Strip (when live traces exist) */}
      {traces.length > 0 && (
        <div className="tiq-card rounded-2xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-slate-100">Latest Live Traces</h3>
            <button
              onClick={() => onNavigateTab("traces")}
              className="text-xs text-violet-300 hover:text-violet-200 font-medium"
            >
              View All →
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-slate-500 border-b border-violet-500/15">
                  <th className="pb-2 font-medium">Status</th>
                  <th className="pb-2 font-medium">Query</th>
                  <th className="pb-2 font-medium">Model</th>
                  <th className="pb-2 font-medium text-right">Latency</th>
                  <th className="pb-2 font-medium text-right">Cost</th>
                  <th className="pb-2 font-medium text-right">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-violet-500/10">
                {traces.slice(0, 5).map((t) => (
                  <tr
                    key={t.trace_id}
                    onClick={() => onSelectTrace(t)}
                    className="hover:bg-violet-500/10 cursor-pointer transition-colors"
                  >
                    <td className="py-2.5 pr-2">
                      <span
                        className={`inline-block w-2 h-2 rounded-full ${
                          t.status === "error" ? "bg-rose-400" : "bg-emerald-400"
                        }`}
                      />
                    </td>
                    <td className="py-2.5 pr-3 text-slate-200 max-w-[280px] truncate">
                      {t.query}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-400">
                      {t.model || "unknown"}
                    </td>
                    <td className="py-2.5 text-right font-mono text-cyan-300">
                      {formatMs(t.total_latency_ms)}
                    </td>
                    <td className="py-2.5 text-right font-mono text-amber-300">
                      {formatUsd(t.total_cost_usd)}
                    </td>
                    <td className="py-2.5 text-right font-mono text-slate-500">
                      {formatTime(t.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
