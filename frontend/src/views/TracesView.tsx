import React, { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Eye, Search } from "lucide-react";
import { formatMs, formatTime, formatUsd, RAGTraceRecord } from "../api/traceiq";

interface TracesViewProps {
  traces: RAGTraceRecord[];
  loading: boolean;
  initialSearch?: string;
  onSelectTrace: (trace: RAGTraceRecord) => void;
}

export const TracesView: React.FC<TracesViewProps> = ({
  traces,
  loading,
  initialSearch = "",
  onSelectTrace,
}) => {
  const [search, setSearch] = useState(initialSearch);
  const [statusFilter, setStatusFilter] = useState<"all" | "success" | "error">("all");

  React.useEffect(() => {
    setSearch(initialSearch);
  }, [initialSearch]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return traces.filter((t) => {
      if (statusFilter !== "all" && t.status !== statusFilter) return false;
      if (!q) return true;
      return (
        t.query.toLowerCase().includes(q) ||
        t.trace_id.toLowerCase().includes(q) ||
        (t.model || "").toLowerCase().includes(q) ||
        (t.session_id || "").toLowerCase().includes(q)
      );
    });
  }, [traces, search, statusFilter]);

  return (
    <div className="space-y-4">
      {/* Filter Toolbar */}
      <div className="tiq-card rounded-2xl p-4 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by query, trace_id, model, or session..."
            className="w-full bg-[#07050E] border border-violet-500/20 rounded-xl pl-9 pr-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-violet-400/60"
          />
        </div>

        <div className="flex items-center gap-2">
          {(["all", "success", "error"] as const).map((s) => (
            <button
              key={s}
              onClick={() => setStatusFilter(s)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition-colors border ${
                statusFilter === s
                  ? "tiq-pill-active text-white border-violet-400/40"
                  : "bg-[#07050E] text-slate-400 border-violet-500/15 hover:text-slate-200"
              }`}
            >
              {s}
            </button>
          ))}
        </div>
      </div>

      {/* Traces Table */}
      <div className="tiq-card rounded-2xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0B0816] border-b border-violet-500/15 text-slate-400">
              <tr>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Trace ID</th>
                <th className="px-4 py-3 font-medium">Query</th>
                <th className="px-4 py-3 font-medium">Model</th>
                <th className="px-4 py-3 font-medium text-right">Tokens</th>
                <th className="px-4 py-3 font-medium text-right">Cost</th>
                <th className="px-4 py-3 font-medium text-right">Latency</th>
                <th className="px-4 py-3 font-medium text-right">Time</th>
                <th className="px-4 py-3 font-medium text-right">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {loading && filtered.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-12 text-center text-slate-500">
                    Loading traces...
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-12 text-center text-slate-500">
                    No matching traces found.
                  </td>
                </tr>
              ) : (
                filtered.map((t) => (
                  <tr
                    key={t.trace_id}
                    onClick={() => onSelectTrace(t)}
                    className="hover:bg-[#161B2A] cursor-pointer transition-colors"
                  >
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border ${
                          t.status === "error"
                            ? "bg-rose-500/10 text-rose-400 border-rose-500/30"
                            : "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                        }`}
                      >
                        {t.status === "error" ? (
                          <AlertTriangle className="w-3 h-3" />
                        ) : (
                          <CheckCircle2 className="w-3 h-3" />
                        )}
                        {t.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-400">
                      {t.trace_id.slice(0, 14)}
                    </td>
                    <td className="px-4 py-3 text-slate-200 max-w-xs truncate">
                      {t.query}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-400">
                      {t.model || "unknown"}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-slate-300">
                      {t.total_tokens ?? "—"}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-amber-300">
                      {formatUsd(t.total_cost_usd)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-cyan-300">
                      {formatMs(t.total_latency_ms)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-slate-500">
                      {formatTime(t.created_at)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectTrace(t);
                        }}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
                      >
                        <Eye className="w-3 h-3" />
                        View
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
