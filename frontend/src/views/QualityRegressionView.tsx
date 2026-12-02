import React from "react";
import {
  AlertOctagon,
  CheckCircle2,
  GitCompare,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  formatMs,
  formatPct,
  formatTime,
  formatUsd,
  QualityMetricsResponse,
  RegressionRunResult,
} from "../api/traceiq";

interface QualityRegressionViewProps {
  quality: QualityMetricsResponse | null;
  regressionRuns: RegressionRunResult[];
  loading: boolean;
}

const categoryBadgeStyle = (category: string): string => {
  switch (category) {
    case "retrieval_drop":
      return "bg-cyan-500/10 text-cyan-300 border-cyan-500/30";
    case "generation_hallucination":
      return "bg-rose-500/10 text-rose-300 border-rose-500/30";
    case "latency_spike":
      return "bg-amber-500/10 text-amber-300 border-amber-500/30";
    case "cost_spike":
      return "bg-violet-500/10 text-violet-300 border-violet-500/30";
    default:
      return "bg-rose-500/10 text-rose-300 border-rose-500/30";
  }
};

export const QualityRegressionView: React.FC<QualityRegressionViewProps> = ({
  quality,
  regressionRuns,
  loading,
}) => {
  const checkRates = Object.entries(quality?.check_pass_rates || {});

  return (
    <div className="space-y-6">
      {/* RAGAS & Deterministic Quality Summary Cards */}
      <div>
        <div className="flex items-center gap-2 mb-3">
          <Sparkles className="w-4 h-4 text-violet-400" />
          <h2 className="text-sm font-semibold text-slate-100">
            RAG Quality Evaluation ({quality?.total_evals || 0} evaluations)
          </h2>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-3">
          {[
            { label: "Faithfulness", value: formatPct(quality?.avg_faithfulness), color: "text-emerald-400" },
            { label: "Answer Relevancy", value: formatPct(quality?.avg_answer_relevancy), color: "text-cyan-400" },
            { label: "Context Precision", value: formatPct(quality?.avg_context_precision), color: "text-violet-400" },
            { label: "Context Recall", value: formatPct(quality?.avg_context_recall), color: "text-indigo-400" },
            { label: "Hallucination Rate", value: formatPct(quality?.hallucination_rate), color: "text-rose-400" },
            {
              label: "Deterministic Pass",
              value: quality?.total_evals ? formatPct(quality.deterministic_pass_rate) : "N/A",
              color: "text-emerald-300",
            },
          ].map((m) => (
            <div
              key={m.label}
              className="bg-[#111520] border border-slate-800/80 rounded-2xl p-4"
            >
              <span className="text-[11px] text-slate-400">{m.label}</span>
              <p className={`text-xl font-semibold font-mono mt-1.5 ${m.color}`}>
                {loading && !quality ? "—" : m.value}
              </p>
            </div>
          ))}
        </div>
      </div>

      {/* Deterministic Check Breakdown & Lowest Faithfulness Traces */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <h3 className="text-sm font-semibold text-slate-100 mb-4">
            Deterministic Rule Pass Rates
          </h3>
          {checkRates.length === 0 ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              No deterministic checks recorded in this window.
            </p>
          ) : (
            <div className="space-y-3.5">
              {checkRates.map(([rule, rate]) => {
                const pct = Math.round(rate * 100);
                return (
                  <div key={rule} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs font-mono">
                      <span className="text-slate-200">{rule}</span>
                      <span className={pct >= 80 ? "text-emerald-400" : "text-rose-400"}>
                        {pct}%
                      </span>
                    </div>
                    <div className="h-2 bg-[#090B10] rounded-full overflow-hidden border border-slate-800">
                      <div
                        className={`h-full rounded-full ${
                          pct >= 80 ? "bg-emerald-400" : "bg-rose-400"
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
          <div className="flex items-center gap-2 mb-4">
            <ShieldAlert className="w-4 h-4 text-rose-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              Lowest Faithfulness Evaluations
            </h3>
          </div>
          {!quality?.lowest_faithfulness_traces?.length ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              No RAGAS faithfulness scores recorded yet.
            </p>
          ) : (
            <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
              {quality.lowest_faithfulness_traces.map((item) => (
                <div
                  key={item.eval_id}
                  className="bg-[#090B10] border border-slate-800/80 rounded-xl p-3 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <p className="text-slate-200 truncate">{item.query}</p>
                    <p className="text-[11px] font-mono text-slate-500 mt-0.5">
                      {item.trace_id || item.eval_id} • {formatTime(item.created_at)}
                    </p>
                  </div>
                  <div className="text-right font-mono shrink-0">
                    <span
                      className={
                        (item.faithfulness ?? 1) < 0.7 ? "text-rose-400 font-semibold" : "text-emerald-400"
                      }
                    >
                      {formatPct(item.faithfulness)}
                    </span>
                    <p className="text-[10px] text-slate-500">
                      halluc: {formatPct(item.hallucination)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Regression Runs & Root-Cause Diagnostics */}
      <div className="bg-[#111520] border border-slate-800/80 rounded-2xl p-5">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              CI/CD Regression Runs & Root-Cause Diagnostics
            </h2>
          </div>
          <span className="text-xs font-mono text-slate-400">
            {regressionRuns.length} run(s)
          </span>
        </div>

        {regressionRuns.length === 0 ? (
          <div className="py-10 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl">
            No regression runs recorded yet. Run <code className="text-cyan-400">scripts/ci_gate.py</code> or{" "}
            <code className="text-cyan-400">scripts/verify_phase4.py</code> to populate regression history.
          </div>
        ) : (
          <div className="space-y-4">
            {regressionRuns.map((run) => {
              const cand = run.summary_metrics as Record<string, number | null | undefined>;
              const base = run.baseline_metrics as Record<string, number | null | undefined>;
              const deltas = run.deltas || {};

              return (
                <div
                  key={run.run_id}
                  className="bg-[#090B10] border border-slate-800/90 rounded-xl p-4 space-y-4"
                >
                  {/* Run Header */}
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <span
                        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                          run.passed
                            ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                            : "bg-rose-500/10 text-rose-400 border-rose-500/30"
                        }`}
                      >
                        {run.passed ? (
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        ) : (
                          <XCircle className="w-3.5 h-3.5" />
                        )}
                        {run.passed ? "PASS" : "FAIL"}
                      </span>
                      <span className="font-mono text-xs text-slate-200">{run.run_id}</span>
                      <span className="text-xs text-slate-500">
                        baseline: <span className="text-slate-300 font-mono">{run.baseline_name}</span>
                      </span>
                    </div>
                    <span className="text-xs font-mono text-slate-500">
                      {formatTime(run.created_at)}
                    </span>
                  </div>

                  {/* Baseline vs Candidate Deltas */}
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs font-mono">
                    {[
                      {
                        label: "Faithfulness",
                        b: formatPct(base.avg_faithfulness),
                        c: formatPct(cand.avg_faithfulness),
                        d: deltas.avg_faithfulness,
                        fmtDelta: (v: number) => `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`,
                        invertGood: false,
                      },
                      {
                        label: "Relevancy",
                        b: formatPct(base.avg_relevancy),
                        c: formatPct(cand.avg_relevancy),
                        d: deltas.avg_relevancy,
                        fmtDelta: (v: number) => `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`,
                        invertGood: false,
                      },
                      {
                        label: "Det. Pass",
                        b: formatPct(base.deterministic_pass_rate),
                        c: formatPct(cand.deterministic_pass_rate),
                        d: deltas.deterministic_pass_rate,
                        fmtDelta: (v: number) => `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`,
                        invertGood: false,
                      },
                      {
                        label: "p95 Latency",
                        b: formatMs(base.p95_latency_ms),
                        c: formatMs(cand.p95_latency_ms),
                        d: deltas.p95_latency_ms,
                        fmtDelta: (v: number) => `${v >= 0 ? "+" : ""}${Math.round(v)}ms`,
                        invertGood: true,
                      },
                      {
                        label: "Total Cost",
                        b: formatUsd(base.total_cost_usd),
                        c: formatUsd(cand.total_cost_usd),
                        d: deltas.total_cost_usd,
                        fmtDelta: (v: number) => `${v >= 0 ? "+" : ""}${formatUsd(v)}`,
                        invertGood: true,
                      },
                    ].map((cell) => {
                      const hasDelta = cell.d !== null && cell.d !== undefined;
                      const isBad =
                        hasDelta && (cell.invertGood ? (cell.d as number) > 0 : (cell.d as number) < 0);
                      return (
                        <div
                          key={cell.label}
                          className="bg-[#111520] border border-slate-800/80 rounded-lg p-2.5"
                        >
                          <span className="text-[10px] text-slate-500">{cell.label}</span>
                          <div className="text-slate-100 font-semibold mt-0.5">{cell.c}</div>
                          <div className="flex items-center justify-between text-[10px] mt-1">
                            <span className="text-slate-500">base {cell.b}</span>
                            {hasDelta && (
                              <span className={isBad ? "text-rose-400" : "text-emerald-400"}>
                                {cell.fmtDelta(cell.d as number)}
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Root-Cause Diagnostics */}
                  {run.root_causes && run.root_causes.length > 0 && (
                    <div className="space-y-2 pt-1">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-rose-400 flex items-center gap-1.5">
                        <AlertOctagon className="w-3.5 h-3.5" />
                        Automated Root-Cause Attribution ({run.root_causes.length})
                      </p>
                      <div className="space-y-2">
                        {run.root_causes.map((rc, idx) => (
                          <div
                            key={idx}
                            className="bg-[#111520] border border-slate-800 rounded-lg p-3 text-xs"
                          >
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`px-2 py-0.5 rounded-md text-[11px] font-mono border ${categoryBadgeStyle(
                                  rc.category
                                )}`}
                              >
                                {rc.category}
                              </span>
                              {rc.affected_cases?.length > 0 && (
                                <span className="text-[11px] font-mono text-slate-400">
                                  cases: {rc.affected_cases.join(", ")}
                                </span>
                              )}
                            </div>
                            <p className="text-slate-300 mt-1.5 leading-relaxed">{rc.explanation}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
