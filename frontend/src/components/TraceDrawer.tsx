import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Coins,
  Cpu,
  FileText,
  Play,
  Sparkles,
  X,
} from "lucide-react";
import {
  EvalRecord,
  formatMs,
  formatPct,
  formatTime,
  formatUsd,
  RAGTraceRecord,
  runEvaluation,
} from "../api/traceiq";

interface TraceDrawerProps {
  trace: RAGTraceRecord | null;
  onClose: () => void;
  onEvalCompleted?: () => void;
}

export const TraceDrawer: React.FC<TraceDrawerProps> = ({
  trace,
  onClose,
  onEvalCompleted,
}) => {
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalResult, setEvalResult] = useState<EvalRecord | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);

  if (!trace) return null;

  const totalMs = Math.max(trace.total_latency_ms || 0, 1);
  const steps = Object.entries(trace.step_latencies || {});
  const accountedMs = steps.reduce((acc, [, v]) => acc + (v || 0), 0);
  const overheadMs = Math.max(0, totalMs - accountedMs);

  // Build sequential waterfall offsets
  let cursorMs = 0;
  const waterfallItems = steps.map(([name, duration]) => {
    const startPct = Math.min(100, (cursorMs / totalMs) * 100);
    const widthPct = Math.max(2, Math.min(100 - startPct, (duration / totalMs) * 100));
    cursorMs += duration;
    const isRetrieval = name.toLowerCase().includes("retriev");
    const colorClass = isRetrieval
      ? "bg-cyan-500/80 border-cyan-400"
      : "bg-violet-500/80 border-violet-400";
    return { name, duration, startPct, widthPct, colorClass };
  });

  const handleRunEval = async () => {
    setEvalLoading(true);
    setEvalError(null);
    try {
      const res = await runEvaluation({
        trace_id: trace.trace_id,
        project_name: trace.project_name,
        run_deterministic: true,
        run_ragas: true,
      });
      setEvalResult(res);
      onEvalCompleted?.();
    } catch (err) {
      setEvalError(err instanceof Error ? err.message : "Evaluation failed");
    } finally {
      setEvalLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
      <div className="w-full max-w-2xl bg-[#0B0816] border-l border-violet-500/20 h-full overflow-y-auto shadow-2xl flex flex-col">
        {/* Header */}
        <div className="sticky top-0 z-10 bg-[#0B0816]/95 backdrop-blur border-b border-violet-500/15 px-6 py-4 flex items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                  trace.status === "error"
                    ? "bg-rose-500/10 text-rose-400 border-rose-500/30"
                    : "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                }`}
              >
                {trace.status === "error" ? (
                  <AlertTriangle className="w-3.5 h-3.5" />
                ) : (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                )}
                {trace.status.toUpperCase()}
              </span>
              <span className="font-mono text-xs text-slate-400">{trace.trace_id}</span>
            </div>
            <p className="text-xs text-slate-500 mt-1 font-mono">
              {trace.project_name} • {formatTime(trace.created_at)}
              {trace.session_id ? ` • session: ${trace.session_id}` : ""}
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition-colors"
            aria-label="Close drawer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 space-y-6">
          {/* Quick Telemetry Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-3">
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <Clock className="w-3.5 h-3.5 text-cyan-400" />
                Total Latency
              </div>
              <p className="text-base font-semibold font-mono text-slate-100 mt-1">
                {formatMs(trace.total_latency_ms)}
              </p>
            </div>
            <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-3">
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <Coins className="w-3.5 h-3.5 text-amber-400" />
                Total Cost
              </div>
              <p className="text-base font-semibold font-mono text-amber-300 mt-1">
                {formatUsd(trace.total_cost_usd)}
              </p>
            </div>
            <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-3">
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <Cpu className="w-3.5 h-3.5 text-violet-400" />
                Model
              </div>
              <p className="text-xs font-mono text-slate-200 mt-1.5 truncate" title={trace.model || "unknown"}>
                {trace.model || "unknown"}
              </p>
            </div>
            <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-3">
              <div className="text-[11px] text-slate-400">Tokens (In / Out)</div>
              <p className="text-sm font-mono text-slate-200 mt-1">
                {trace.input_tokens ?? "—"} / {trace.output_tokens ?? "—"}
              </p>
            </div>
          </div>

          {/* Error Banner if failed */}
          {trace.error && (
            <div className="bg-rose-500/10 border border-rose-500/30 rounded-xl p-4">
              <p className="text-xs font-semibold text-rose-400 uppercase tracking-wider">
                Execution Error
              </p>
              <p className="text-sm text-rose-200 font-mono mt-1 break-words">{trace.error}</p>
            </div>
          )}

          {/* Span Waterfall Timeline */}
          <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
              Span Waterfall Timeline
            </h3>
            <div className="space-y-2.5">
              {/* Root span */}
              <div className="grid grid-cols-12 items-center gap-3 text-xs">
                <span className="col-span-4 font-mono text-slate-200 truncate">rag-request</span>
                <div className="col-span-6 h-5 bg-slate-900 rounded relative overflow-hidden border border-slate-800">
                  <div
                    className="absolute inset-y-0 left-0 bg-emerald-500/60 border-r border-emerald-400 rounded-sm"
                    style={{ width: "100%" }}
                  />
                </div>
                <span className="col-span-2 text-right font-mono text-slate-300">
                  {formatMs(trace.total_latency_ms)}
                </span>
              </div>

              {/* Child spans */}
              {waterfallItems.map((item) => (
                <div key={item.name} className="grid grid-cols-12 items-center gap-3 text-xs">
                  <span className="col-span-4 font-mono text-slate-400 pl-3 truncate">
                    └ {item.name}
                  </span>
                  <div className="col-span-6 h-4 bg-slate-900 rounded relative overflow-hidden border border-slate-800/80">
                    <div
                      className={`absolute inset-y-0 rounded-sm border ${item.colorClass}`}
                      style={{
                        left: `${item.startPct}%`,
                        width: `${item.widthPct}%`,
                      }}
                    />
                  </div>
                  <span className="col-span-2 text-right font-mono text-slate-400">
                    {formatMs(item.duration)}
                  </span>
                </div>
              ))}

              {overheadMs > 1 && steps.length > 0 && (
                <div className="grid grid-cols-12 items-center gap-3 text-xs">
                  <span className="col-span-4 font-mono text-slate-500 pl-3 truncate">
                    └ orchestration
                  </span>
                  <div className="col-span-6 h-4 bg-slate-900 rounded relative overflow-hidden border border-slate-800/50">
                    <div
                      className="absolute inset-y-0 right-0 bg-slate-600/50 rounded-sm"
                      style={{ width: `${Math.max(2, (overheadMs / totalMs) * 100)}%` }}
                    />
                  </div>
                  <span className="col-span-2 text-right font-mono text-slate-500">
                    {formatMs(overheadMs)}
                  </span>
                </div>
              )}
            </div>
          </div>

          {/* Query & Answer */}
          <div className="space-y-3">
            <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                User Query
              </h3>
              <p className="text-sm text-slate-100 mt-1.5 whitespace-pre-wrap">{trace.query}</p>
              {trace.retrieval_query && trace.retrieval_query !== trace.query && (
                <div className="mt-3 pt-3 border-t border-slate-800/80">
                  <span className="text-[11px] font-mono text-cyan-400">
                    Rewritten Retrieval Query:
                  </span>
                  <p className="text-xs text-slate-300 mt-1 font-mono">{trace.retrieval_query}</p>
                </div>
              )}
            </div>

            <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Generated Answer
              </h3>
              <p className="text-sm text-slate-200 mt-1.5 whitespace-pre-wrap leading-relaxed">
                {trace.answer || <span className="text-slate-500 italic">No answer recorded</span>}
              </p>
            </div>
          </div>

          {/* Retrieved Contexts */}
          <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <FileText className="w-3.5 h-3.5 text-cyan-400" />
                Retrieved Chunks ({trace.contexts?.length || 0})
              </h3>
              {trace.sources?.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {trace.sources.map((s, idx) => (
                    <span
                      key={idx}
                      className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700"
                    >
                      {s.file}
                      {s.page ? ` p.${s.page}` : ""}
                    </span>
                  ))}
                </div>
              )}
            </div>
            {trace.contexts && trace.contexts.length > 0 ? (
              <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                {trace.contexts.map((chunk, i) => (
                  <div
                    key={i}
                    className="p-3 rounded-lg bg-[#090B10] border border-slate-800/90 text-xs text-slate-300 font-mono leading-relaxed"
                  >
                    <span className="text-cyan-400 mr-2">[{i + 1}]</span>
                    {chunk}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No retrieved contexts attached to this trace.</p>
            )}
          </div>

          {/* On-Demand Quality Eval */}
          <div className="bg-[#111520] border border-slate-800/80 rounded-xl p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-violet-400" />
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  On-Demand Quality Evaluation
                </h3>
              </div>
              <button
                onClick={handleRunEval}
                disabled={evalLoading}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-violet-600 hover:bg-violet-500 disabled:opacity-50 text-white transition-colors"
              >
                <Play className="w-3.5 h-3.5" />
                {evalLoading ? "Evaluating..." : "Run Eval"}
              </button>
            </div>

            {evalError && (
              <p className="text-xs text-rose-400 mt-3 font-mono">{evalError}</p>
            )}

            {evalResult && (
              <div className="mt-4 pt-3 border-t border-slate-800/80 grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs">
                <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800">
                  <span className="text-slate-400">Deterministic</span>
                  <p className={evalResult.deterministic_passed ? "text-emerald-400 font-mono font-semibold mt-0.5" : "text-rose-400 font-mono font-semibold mt-0.5"}>
                    {evalResult.deterministic_passed ? "PASS" : "FAIL"} ({formatPct(evalResult.deterministic_pass_rate)})
                  </p>
                </div>
                <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800">
                  <span className="text-slate-400">Faithfulness</span>
                  <p className="text-slate-100 font-mono font-semibold mt-0.5">
                    {formatPct(evalResult.faithfulness)}
                  </p>
                </div>
                <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800">
                  <span className="text-slate-400">Relevancy</span>
                  <p className="text-slate-100 font-mono font-semibold mt-0.5">
                    {formatPct(evalResult.answer_relevancy)}
                  </p>
                </div>
                <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800">
                  <span className="text-slate-400">Ctx Precision</span>
                  <p className="text-slate-100 font-mono font-semibold mt-0.5">
                    {formatPct(evalResult.context_precision)}
                  </p>
                </div>
                <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800">
                  <span className="text-slate-400">Hallucination</span>
                  <p className="text-rose-300 font-mono font-semibold mt-0.5">
                    {formatPct(evalResult.hallucination)}
                  </p>
                </div>
                <div className="bg-[#090B10] rounded-lg p-2.5 border border-slate-800">
                  <span className="text-slate-400">RAGAS Status</span>
                  <p className="text-slate-300 font-mono mt-0.5">{evalResult.ragas_status}</p>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
