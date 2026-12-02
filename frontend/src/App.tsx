import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  FolderKanban,
  LayoutDashboard,
  ListTree,
  RefreshCw,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";
import {
  CostMetricsResponse,
  fetchCostMetrics,
  fetchHealth,
  fetchLatencyMetrics,
  fetchQualityMetrics,
  fetchRecentTraces,
  fetchRegressionRuns,
  HealthResponse,
  LatencyMetricsResponse,
  QualityMetricsResponse,
  RAGTraceRecord,
  RegressionRunResult,
  TimeWindow,
  TRACEIQ_API_URL,
} from "./api/traceiq";
import { TraceDrawer } from "./components/TraceDrawer";
import { OverviewView } from "./views/OverviewView";
import { PerformanceCostView } from "./views/PerformanceCostView";
import { QualityRegressionView } from "./views/QualityRegressionView";
import { TracesView } from "./views/TracesView";

type NavTab = "overview" | "traces" | "performance" | "quality";

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: React.ReactNode }> = [
  { id: "overview", label: "Overview", icon: <LayoutDashboard className="w-4 h-4" /> },
  { id: "traces", label: "Traces", icon: <ListTree className="w-4 h-4" /> },
  { id: "performance", label: "Performance & Cost", icon: <BarChart3 className="w-4 h-4" /> },
  { id: "quality", label: "Quality & Regression", icon: <ShieldCheck className="w-4 h-4" /> },
];

const WINDOWS: TimeWindow[] = ["1h", "24h", "7d", "all"];

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [windowVal, setWindowVal] = useState<TimeWindow>("24h");
  const [projectFilter, setProjectFilter] = useState<string>("all-projects");

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [connected, setConnected] = useState<boolean>(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [lastUpdated, setLastUpdated] = useState<string>("—");

  const [latency, setLatency] = useState<LatencyMetricsResponse | null>(null);
  const [cost, setCost] = useState<CostMetricsResponse | null>(null);
  const [quality, setQuality] = useState<QualityMetricsResponse | null>(null);
  const [traces, setTraces] = useState<RAGTraceRecord[]>([]);
  const [regressionRuns, setRegressionRuns] = useState<RegressionRunResult[]>([]);

  const [selectedTrace, setSelectedTrace] = useState<RAGTraceRecord | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    const proj = projectFilter === "all-projects" ? undefined : projectFilter;
    try {
      const [h, lat, cst, trc, qual, reg] = await Promise.all([
        fetchHealth(),
        fetchLatencyMetrics(windowVal, proj),
        fetchCostMetrics(windowVal, proj),
        fetchRecentTraces(50, proj),
        fetchQualityMetrics(windowVal, proj),
        fetchRegressionRuns(20),
      ]);
      setHealth(h);
      setConnected(true);
      setApiError(null);
      setLatency(lat);
      setCost(cst);
      setTraces(trc);
      setQuality(qual);
      setRegressionRuns(reg);
      setLastUpdated(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }));
    } catch (err) {
      setConnected(false);
      setApiError(
        err instanceof Error
          ? err.message
          : `Unable to reach TraceIQ server at ${TRACEIQ_API_URL}`
      );
    } finally {
      setLoading(false);
    }
  }, [windowVal, projectFilter]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const availableProjects = useMemo(() => {
    const set = new Set<string>(["pdf-qna-assistant"]);
    traces.forEach((t) => {
      if (t.project_name) set.add(t.project_name);
    });
    return Array.from(set);
  }, [traces]);

  const activeTitle = NAV_ITEMS.find((n) => n.id === activeTab)?.label || "Overview";

  return (
    <div className="min-h-screen bg-[#090B10] text-slate-100 flex flex-col md:flex-row">
      {/* Left Sidebar */}
      <aside className="w-full md:w-64 bg-[#0D111A] border-b md:border-b-0 md:border-r border-slate-800/80 flex flex-col shrink-0">
        <div className="px-5 py-5 border-b border-slate-800/80 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-cyan-500 to-violet-600 flex items-center justify-center shadow-lg shadow-cyan-500/20">
              <Activity className="w-4 h-4 text-white" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-slate-50">TraceIQ</h1>
              <p className="text-[10px] font-mono text-slate-500">AI Health Console</p>
            </div>
          </div>
          {health?.version && (
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700/80">
              v{health.version}
            </span>
          )}
        </div>

        <nav className="p-3 flex md:flex-col gap-1 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl text-xs font-medium transition-all whitespace-nowrap ${
                  active
                    ? "bg-cyan-500/12 text-cyan-300 border border-cyan-500/30 shadow-sm"
                    : "text-slate-400 hover:text-slate-100 hover:bg-[#161B2A] border border-transparent"
                }`}
              >
                <span className={active ? "text-cyan-400" : "text-slate-500"}>{item.icon}</span>
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="hidden md:block mt-auto p-4 border-t border-slate-800/80 space-y-2">
          <div className="text-[11px] text-slate-500 font-mono truncate" title={TRACEIQ_API_URL}>
            API: {TRACEIQ_API_URL}
          </div>
          {health && (
            <div className="text-[11px] font-mono text-slate-400 flex items-center justify-between">
              <span>Traces: {health.total_traces}</span>
              <span>Evals: {health.total_evals ?? 0}</span>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Header Bar */}
        <header className="sticky top-0 z-30 bg-[#090B10]/90 backdrop-blur border-b border-slate-800/80 px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h2 className="text-base font-semibold text-slate-100">{activeTitle}</h2>
            <span className="hidden sm:inline-block text-[11px] font-mono text-slate-500">
              Updated {lastUpdated}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {/* Project Filter */}
            <div className="flex items-center gap-1.5 bg-[#111520] border border-slate-800 rounded-xl px-2.5 py-1.5">
              <FolderKanban className="w-3.5 h-3.5 text-slate-400" />
              <select
                value={projectFilter}
                onChange={(e) => setProjectFilter(e.target.value)}
                className="bg-transparent text-xs text-slate-200 focus:outline-none cursor-pointer"
                aria-label="Project filter"
              >
                <option value="all-projects" className="bg-[#111520]">
                  All Projects
                </option>
                {availableProjects.map((p) => (
                  <option key={p} value={p} className="bg-[#111520]">
                    {p}
                  </option>
                ))}
              </select>
            </div>

            {/* Time Window Selector */}
            <div className="flex items-center bg-[#111520] border border-slate-800 rounded-xl p-0.5">
              {WINDOWS.map((w) => (
                <button
                  key={w}
                  onClick={() => setWindowVal(w)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-mono transition-colors ${
                    windowVal === w
                      ? "bg-cyan-500/20 text-cyan-300 font-semibold"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {w}
                </button>
              ))}
            </div>

            {/* Refresh Button */}
            <button
              onClick={loadAll}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#111520] hover:bg-[#161B2A] border border-slate-800 text-xs text-slate-200 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-cyan-400 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>

            {/* Connection Status Pill */}
            <div
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border ${
                connected
                  ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                  : "bg-rose-500/10 text-rose-400 border-rose-500/30"
              }`}
            >
              {connected ? (
                <>
                  <Wifi className="w-3.5 h-3.5" />
                  <span>Connected</span>
                </>
              ) : (
                <>
                  <WifiOff className="w-3.5 h-3.5" />
                  <span>Offline</span>
                </>
              )}
            </div>
          </div>
        </header>

        {/* Disconnected Banner */}
        {!connected && apiError && (
          <div className="mx-6 mt-5 bg-rose-500/10 border border-rose-500/30 rounded-2xl p-4 text-xs text-rose-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <p className="font-semibold text-rose-300">
                Cannot connect to TraceIQ API ({TRACEIQ_API_URL})
              </p>
              <p className="text-rose-200/80 mt-0.5 font-mono">{apiError}</p>
            </div>
            <button
              onClick={loadAll}
              className="px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/30 shrink-0"
            >
              Retry Connection
            </button>
          </div>
        )}

        {/* Active View */}
        <main className="p-6 flex-1">
          {activeTab === "overview" && (
            <OverviewView
              latency={latency}
              cost={cost}
              quality={quality}
              traces={traces}
              loading={loading}
              onSelectTrace={setSelectedTrace}
              onNavigateTab={setActiveTab}
            />
          )}
          {activeTab === "traces" && (
            <TracesView
              traces={traces}
              loading={loading}
              onSelectTrace={setSelectedTrace}
            />
          )}
          {activeTab === "performance" && (
            <PerformanceCostView latency={latency} cost={cost} loading={loading} />
          )}
          {activeTab === "quality" && (
            <QualityRegressionView
              quality={quality}
              regressionRuns={regressionRuns}
              loading={loading}
            />
          )}
        </main>
      </div>

      {/* Trace Detail Drawer */}
      <TraceDrawer
        trace={selectedTrace}
        onClose={() => setSelectedTrace(null)}
        onEvalCompleted={loadAll}
      />
    </div>
  );
}

export default App;
