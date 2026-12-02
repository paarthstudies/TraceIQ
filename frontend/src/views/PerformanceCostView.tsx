import React from "react";
import { AlertTriangle, Coins, Clock, Cpu, Layers } from "lucide-react";
import {
  CostMetricsResponse,
  formatMs,
  formatUsd,
  LatencyMetricsResponse,
} from "../api/traceiq";
import { DailySpendChart } from "../components/Charts";

interface PerformanceCostViewProps {
  latency: LatencyMetricsResponse | null;
  cost: CostMetricsResponse | null;
  loading: boolean;
}

export const PerformanceCostView: React.FC<PerformanceCostViewProps> = ({
  latency,
  cost,
  loading,
}) => {
  const overall = latency?.overall;
  const components = Object.entries(latency?.by_component || {});
  const models = Object.entries(cost?.cost_by_model || {});
  const sessions = Object.entries(cost?.cost_by_session || {});

  const budgetPct =
    cost && cost.daily_budget_usd > 0
      ? Math.min(100, Math.round((cost.current_daily_spend_usd / cost.daily_budget_usd) * 100))
      : 0;

  return (
    <div className="space-y-6">
      {/* Budget Alert Banner */}
      {cost?.budget_alert && (
        <div className="bg-rose-500/10 border border-rose-500/30 rounded-2xl p-4 flex items-center gap-3">
          <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0" />
          <div className="text-xs">
            <p className="font-semibold text-rose-300">Daily Budget Threshold Exceeded</p>
            <p className="text-rose-200/80 mt-0.5">
              Current daily spend ({formatUsd(cost.current_daily_spend_usd)}) has reached or
              exceeded TRACEIQ_DAILY_BUDGET_USD ({formatUsd(cost.daily_budget_usd)}).
            </p>
          </div>
        </div>
      )}

      {/* p50 / p95 / p99 / avg Latency Summary */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "p50 Latency", value: formatMs(overall?.p50), accent: "text-cyan-400" },
          { label: "p95 Latency", value: formatMs(overall?.p95), accent: "text-violet-400" },
          { label: "p99 Latency", value: formatMs(overall?.p99), accent: "text-amber-300" },
          { label: "Avg / Max", value: `${formatMs(overall?.avg)} / ${formatMs(overall?.max)}`, accent: "text-slate-100" },
        ].map((card) => (
          <div
            key={card.label}
            className="bg-[#111520] border border-slate-800/80 rounded-2xl p-4"
          >
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>{card.label}</span>
              <Clock className="w-3.5 h-3.5 text-slate-500" />
            </div>
            <p className={`text-xl font-semibold font-mono mt-2 ${card.accent}`}>
              {loading && !latency ? "—" : card.value}
            </p>
          </div>
        ))}
      </div>

      {/* Component Latencies & Daily Spend Trend */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Component Breakdown */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <div className="flex items-center gap-2 mb-4">
            <Layers className="w-4 h-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Component Latency Percentiles
            </h2>
          </div>
          {components.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">No component telemetry yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-800">
                    <th className="pb-2 font-medium">Component</th>
                    <th className="pb-2 font-medium text-right">Samples</th>
                    <th className="pb-2 font-medium text-right">p50</th>
                    <th className="pb-2 font-medium text-right">p95</th>
                    <th className="pb-2 font-medium text-right">p99</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono">
                  {components.map(([comp, stats]) => (
                    <tr key={comp}>
                      <td className="py-2.5 text-slate-200">{comp}</td>
                      <td className="py-2.5 text-right text-slate-400">{stats.sample_count}</td>
                      <td className="py-2.5 text-right text-cyan-300">{formatMs(stats.p50)}</td>
                      <td className="py-2.5 text-right text-violet-300">{formatMs(stats.p95)}</td>
                      <td className="py-2.5 text-right text-amber-300">{formatMs(stats.p99)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Daily Spend & Budget */}
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Coins className="w-4 h-4 text-amber-400" />
                <h2 className="text-sm font-semibold text-slate-100">Daily Spend Trend</h2>
              </div>
              <span className="text-xs font-mono text-slate-400">
                Today: <span className="text-amber-300">{formatUsd(cost?.current_daily_spend_usd)}</span> /{" "}
                {formatUsd(cost?.daily_budget_usd)}
              </span>
            </div>

            {/* Budget bar */}
            <div className="h-1.5 w-full bg-[#090B10] rounded-full overflow-hidden border border-slate-800 mb-3">
              <div
                className={`h-full rounded-full ${
                  cost?.budget_alert ? "bg-rose-500" : "bg-amber-400"
                }`}
                style={{ width: `${budgetPct}%` }}
              />
            </div>
          </div>

          <DailySpendChart data={cost?.daily_cost_trend || []} />
        </div>
      </div>

      {/* Cost by Model & Cost by Session */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <div className="flex items-center gap-2 mb-4">
            <Cpu className="w-4 h-4 text-violet-400" />
            <h2 className="text-sm font-semibold text-slate-100">Cost by Model</h2>
          </div>
          {models.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">No model cost data yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-800">
                    <th className="pb-2 font-medium">Model</th>
                    <th className="pb-2 font-medium text-right">Reqs</th>
                    <th className="pb-2 font-medium text-right">Tokens</th>
                    <th className="pb-2 font-medium text-right">Avg / Req</th>
                    <th className="pb-2 font-medium text-right">Total Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono">
                  {models.map(([model, stats]) => (
                    <tr key={model}>
                      <td className="py-2.5 text-slate-200">{model}</td>
                      <td className="py-2.5 text-right text-slate-400">{stats.requests}</td>
                      <td className="py-2.5 text-right text-slate-300">
                        {stats.total_tokens.toLocaleString()}
                      </td>
                      <td className="py-2.5 text-right text-slate-400">
                        {formatUsd(stats.avg_cost_per_request)}
                      </td>
                      <td className="py-2.5 text-right text-amber-300">
                        {formatUsd(stats.cost_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <h2 className="text-sm font-semibold text-slate-100 mb-4">Cost by Session</h2>
          {sessions.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">No session-scoped traces yet.</p>
          ) : (
            <div className="overflow-x-auto max-h-60 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-800">
                    <th className="pb-2 font-medium">Session ID</th>
                    <th className="pb-2 font-medium text-right">Requests</th>
                    <th className="pb-2 font-medium text-right">Tokens</th>
                    <th className="pb-2 font-medium text-right">Spend</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono">
                  {sessions.map(([sid, stats]) => (
                    <tr key={sid}>
                      <td className="py-2.5 text-slate-200 truncate max-w-[160px]">{sid}</td>
                      <td className="py-2.5 text-right text-slate-400">{stats.requests}</td>
                      <td className="py-2.5 text-right text-slate-300">
                        {stats.total_tokens.toLocaleString()}
                      </td>
                      <td className="py-2.5 text-right text-amber-300">
                        {formatUsd(stats.cost_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Top Slowest & Most Expensive Requests */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <h2 className="text-sm font-semibold text-slate-100 mb-4">Top Slowest Requests</h2>
          {!latency?.top_slowest?.length ? (
            <p className="text-xs text-slate-500 py-6 text-center">No requests recorded.</p>
          ) : (
            <div className="space-y-2.5">
              {latency.top_slowest.slice(0, 6).map((item) => (
                <div
                  key={item.trace_id}
                  className="bg-[#090B10] border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <p className="text-slate-200 truncate">{item.query}</p>
                    <p className="text-[11px] font-mono text-slate-500 mt-0.5">
                      {item.model || "unknown"} • {item.trace_id.slice(0, 12)}
                    </p>
                  </div>
                  <span className="font-mono text-rose-300 font-semibold shrink-0">
                    {formatMs(item.total_latency_ms)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <h2 className="text-sm font-semibold text-slate-100 mb-4">Most Expensive Requests</h2>
          {!cost?.most_expensive_requests?.length ? (
            <p className="text-xs text-slate-500 py-6 text-center">No requests recorded.</p>
          ) : (
            <div className="space-y-2.5">
              {cost.most_expensive_requests.slice(0, 6).map((item) => (
                <div
                  key={item.trace_id}
                  className="bg-[#090B10] border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <p className="text-slate-200 truncate">{item.query}</p>
                    <p className="text-[11px] font-mono text-slate-500 mt-0.5">
                      {item.total_tokens.toLocaleString()} tokens • {item.model || "unknown"}
                    </p>
                  </div>
                  <span className="font-mono text-amber-300 font-semibold shrink-0">
                    {formatUsd(item.total_cost_usd)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
