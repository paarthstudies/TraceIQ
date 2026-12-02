import React from "react";
import { Activity, AlertCircle, Coins, Gauge, ShieldCheck } from "lucide-react";
import {
  CostMetricsResponse,
  formatMs,
  formatPct,
  formatTime,
  formatUsd,
  LatencyMetricsResponse,
  QualityMetricsResponse,
  RAGTraceRecord,
} from "../api/traceiq";
import { LatencyTrendChart, QualityArcGauge, Sparkline } from "../components/Charts";

interface OverviewViewProps {
  latency: LatencyMetricsResponse | null;
  cost: CostMetricsResponse | null;
  quality: QualityMetricsResponse | null;
  traces: RAGTraceRecord[];
  loading: boolean;
  onSelectTrace: (trace: RAGTraceRecord) => void;
  onNavigateTab: (tab: "overview" | "traces" | "performance" | "quality") => void;
}

export const OverviewView: React.FC<OverviewViewProps> = ({
  latency,
  cost,
  quality,
  traces,
  loading,
  onSelectTrace,
  onNavigateTab,
}) => {
  const orderedTraces = [...traces].slice(0, 20).reverse();
  const latSpark = orderedTraces.map((t) => t.total_latency_ms || 0);
  const costSpark = orderedTraces.map((t) => t.total_cost_usd || 0);
  const tokenSpark = orderedTraces.map((t) => t.total_tokens || 0);

  // Composite AI Health Score: prefer avg_faithfulness if available, else deterministic_pass_rate
  let aiHealthScore: number | null = null;
  let healthSublabel = "Awaiting evaluations";
  if (quality && quality.total_evals > 0) {
    if (quality.avg_faithfulness !== null && quality.avg_faithfulness !== undefined) {
      aiHealthScore = quality.avg_faithfulness;
      healthSublabel = `Based on ${quality.total_evals} eval(s) • Det. Pass ${formatPct(quality.deterministic_pass_rate)}`;
    } else {
      aiHealthScore = quality.deterministic_pass_rate;
      healthSublabel = `Deterministic pass rate (${quality.total_evals} evals)`;
    }
  }

  const totalRequests = cost?.total_requests ?? latency?.sample_count ?? 0;
  const errorCount = traces.filter((t) => t.status === "error").length;

  const components = Object.entries(latency?.by_component || {});
  const maxCompP95 = Math.max(...components.map(([, v]) => v.p95 || 0), 1);

  return (
    <div className="space-y-6">
      {/* Top 4 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {/* Card 1: Total Requests */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Total Requests</span>
            <span className="p-1.5 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
              <Activity className="w-4 h-4" />
            </span>
          </div>
          <div className="mt-3 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-semibold font-mono text-slate-50">
              {loading && !latency ? "—" : totalRequests.toLocaleString()}
            </span>
            {errorCount > 0 && (
              <span className="inline-flex items-center gap-1 text-[11px] font-mono text-rose-400 bg-rose-500/10 px-2 py-0.5 rounded-full border border-rose-500/20">
                <AlertCircle className="w-3 h-3" /> {errorCount} err
              </span>
            )}
          </div>
          <div className="mt-3">
            <Sparkline values={tokenSpark} color="#38BDF8" />
          </div>
        </div>

        {/* Card 2: p95 Latency */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">p95 Latency</span>
            <span className="p-1.5 rounded-lg bg-violet-500/10 text-violet-400 border border-violet-500/20">
              <Gauge className="w-4 h-4" />
            </span>
          </div>
          <div className="mt-3 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-semibold font-mono text-slate-50">
              {loading && !latency ? "—" : formatMs(latency?.overall.p95)}
            </span>
            <span className="text-[11px] font-mono text-slate-400">
              p50 {formatMs(latency?.overall.p50)}
            </span>
          </div>
          <div className="mt-3">
            <Sparkline values={latSpark} color="#A78BFA" />
          </div>
        </div>

        {/* Card 3: Total Spend */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Total Spend</span>
            <span className="p-1.5 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
              <Coins className="w-4 h-4" />
            </span>
          </div>
          <div className="mt-3 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-semibold font-mono text-amber-300">
              {loading && !cost ? "—" : formatUsd(cost?.total_cost_usd)}
            </span>
            <span className="text-[11px] font-mono text-slate-400">
              avg {formatUsd(cost?.avg_cost_per_request)}
            </span>
          </div>
          <div className="mt-3">
            <Sparkline values={costSpark} color="#FBBF24" />
          </div>
        </div>

        {/* Card 4: AI Health / Quality */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">AI Quality / Health</span>
            <span className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <ShieldCheck className="w-4 h-4" />
            </span>
          </div>
          <div className="mt-3 flex items-baseline justify-between gap-2">
            <span className="text-2xl font-semibold font-mono text-emerald-400">
              {aiHealthScore !== null ? formatPct(aiHealthScore) : "N/A"}
            </span>
            <span className="text-[11px] font-mono text-slate-400">
              {quality?.total_evals || 0} evals
            </span>
          </div>
          <div className="mt-3 flex items-center justify-between text-[11px] font-mono text-slate-500">
            <span>Hallucination: {formatPct(quality?.hallucination_rate)}</span>
            <span>Det: {quality?.total_evals ? formatPct(quality.deterministic_pass_rate) : "N/A"}</span>
          </div>
        </div>
      </div>

      {/* Main Chart + Radial Arc Gauge */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Latency & Request Telemetry Trend
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Hover any point for cost/model details • Click to inspect span waterfall
              </p>
            </div>
            <button
              onClick={() => onNavigateTab("performance")}
              className="text-xs text-cyan-400 hover:text-cyan-300 font-medium"
            >
              Deep Dive →
            </button>
          </div>
          <LatencyTrendChart traces={traces} onSelectTrace={onSelectTrace} />
        </div>

        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">AI Health Console</h2>
            <button
              onClick={() => onNavigateTab("quality")}
              className="text-xs text-violet-400 hover:text-violet-300 font-medium"
            >
              Evals →
            </button>
          </div>
          <div className="my-4">
            <QualityArcGauge
              score={aiHealthScore}
              label="Faithfulness & Grounding Index"
              sublabel={healthSublabel}
            />
          </div>
          <div className="grid grid-cols-2 gap-2 pt-3 border-t border-slate-800/80 text-xs">
            <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800/70">
              <span className="text-slate-500">Relevancy</span>
              <p className="font-mono text-slate-200 font-medium mt-0.5">
                {formatPct(quality?.avg_answer_relevancy)}
              </p>
            </div>
            <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800/70">
              <span className="text-slate-500">Ctx Precision</span>
              <p className="font-mono text-slate-200 font-medium mt-0.5">
                {formatPct(quality?.avg_context_precision)}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Component Latency Summary + Recent Traces Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Component Latency Summary */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <h2 className="text-sm font-semibold text-slate-100 mb-4">
            Component Latency Breakdown
          </h2>
          {components.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              No component step latencies recorded yet.
            </p>
          ) : (
            <div className="space-y-4">
              {components.map(([name, stats]) => {
                const pctWidth = Math.max(8, Math.round((stats.p95 / maxCompP95) * 100));
                const isRetrieval = name.toLowerCase().includes("retriev");
                return (
                  <div key={name} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-mono text-slate-200">{name}</span>
                      <span className="font-mono text-slate-400">
                        p50 {formatMs(stats.p50)} • p95{" "}
                        <span className="text-slate-100">{formatMs(stats.p95)}</span>
                      </span>
                    </div>
                    <div className="h-2 bg-[#090B10] rounded-full overflow-hidden border border-slate-800">
                      <div
                        className={`h-full rounded-full ${
                          isRetrieval ? "bg-cyan-400" : "bg-violet-400"
                        }`}
                        style={{ width: `${pctWidth}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Recent Traces Preview */}
        <div className="lg:col-span-2 bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-100">Recent Traces</h2>
            <button
              onClick={() => onNavigateTab("traces")}
              className="text-xs text-cyan-400 hover:text-cyan-300 font-medium"
            >
              View All Traces →
            </button>
          </div>
          {traces.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              No traces found. Run a query on your RAG API (:8000) to see live traces.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-800/80">
                    <th className="pb-2.5 font-medium">Status</th>
                    <th className="pb-2.5 font-medium">Query</th>
                    <th className="pb-2.5 font-medium">Model</th>
                    <th className="pb-2.5 font-medium text-right">Latency</th>
                    <th className="pb-2.5 font-medium text-right">Cost</th>
                    <th className="pb-2.5 font-medium text-right">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/50">
                  {traces.slice(0, 6).map((t) => (
                    <tr
                      key={t.trace_id}
                      onClick={() => onSelectTrace(t)}
                      className="hover:bg-[#161B2A] cursor-pointer transition-colors"
                    >
                      <td className="py-2.5 pr-2">
                        <span
                          className={`inline-block w-2 h-2 rounded-full ${
                            t.status === "error" ? "bg-rose-400" : "bg-emerald-400"
                          }`}
                        />
                      </td>
                      <td className="py-2.5 pr-3 text-slate-200 max-w-[240px] truncate">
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
          )}
        </div>
      </div>
    </div>
  );
};
