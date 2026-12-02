import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  BarChart3,
  Bell,
  FolderKanban,
  LayoutDashboard,
  ListTree,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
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
  const [searchQuery, setSearchQuery] = useState<string>("");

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
      setLastUpdated(
        new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        })
      );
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

  const alertCount = useMemo(() => {
    let count = 0;
    if (cost?.budget_alert) count += 1;
    count += traces.filter((t) => t.status === "error").length;
    count += regressionRuns.filter((r) => !r.passed).length;
    return count;
  }, [cost, traces, regressionRuns]);

  const handleGlobalSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (searchQuery.trim()) {
      setActiveTab("traces");
    }
  };

  return (
    <div className="relative min-h-screen bg-[#07050E] text-slate-100 flex flex-col md:flex-row overflow-x-hidden">
      {/* Subtle Ambient Violet Glows */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden z-0">
        <div className="absolute -top-40 right-[-10%] w-[560px] h-[560px] rounded-full bg-violet-700/20 blur-[130px]" />
        <div className="absolute -bottom-44 left-[-8%] w-[460px] h-[460px] rounded-full bg-indigo-700/15 blur-[130px]" />
      </div>

      {/* Left Sidebar */}
      <aside className="relative z-10 w-full md:w-64 bg-[#0A0714]/90 backdrop-blur-xl border-b md:border-b-0 md:border-r border-violet-500/15 flex flex-col shrink-0">
        <div className="px-5 py-5 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-cyan-400 via-violet-500 to-fuchsia-500 flex items-center justify-center shadow-lg shadow-violet-600/30">
              <Sparkles className="w-4 h-4 text-white" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">TraceIQ</h1>
            </div>
          </div>
          {health?.version && (
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-violet-500/15 text-violet-300 border border-violet-500/25">
              v{health.version}
            </span>
          )}
        </div>

        <nav className="px-3.5 py-2 flex md:flex-col gap-1.5 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`flex items-center gap-3 px-4 py-2.5 rounded-full text-xs font-medium transition-all whitespace-nowrap ${
                  active
                    ? "tiq-pill-active text-white"
                    : "text-slate-400 hover:text-slate-100 hover:bg-violet-500/10"
                }`}
              >
                <span className={active ? "text-white" : "text-slate-400"}>{item.icon}</span>
                {item.label}
              </button>
            );
          })}
        </nav>

        {/* Bottom Glowing Status Orb Card */}
        <div className="hidden md:flex flex-col items-center mt-auto p-5">
          <a
            href={`${TRACEIQ_API_URL}/docs`}
            target="_blank"
            rel="noreferrer"
            className="tiq-orb w-44 h-44 rounded-full flex flex-col items-center justify-center text-center p-4 transition-transform hover:scale-[1.02]"
            title="Open TraceIQ FastAPI Swagger Docs"
          >
            <span className="text-sm font-semibold text-white">TraceIQ API</span>
            <span className="text-[11px] text-violet-200/80 mt-1 leading-snug">
              {connected
                ? `${health?.total_traces ?? 0} traces • ${health?.total_evals ?? 0} evals`
                : "Start server on :8001"}
            </span>
            <span className="mt-2.5 text-[10px] font-mono px-2.5 py-0.5 rounded-full bg-violet-500/20 text-violet-200 border border-violet-400/30">
              Open /docs ↗
            </span>
          </a>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="relative z-10 flex-1 flex flex-col min-w-0">
        {/* Top Header Bar */}
        <header className="sticky top-0 z-30 bg-[#07050E]/80 backdrop-blur-xl border-b border-violet-500/15 px-6 py-3.5 flex flex-wrap items-center justify-between gap-3">
          {/* Search Input */}
          <form onSubmit={handleGlobalSearchSubmit} className="relative flex-1 min-w-[200px] max-w-sm">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search traces, models, or sessions..."
              className="w-full bg-[#100C20]/90 border border-violet-500/20 rounded-xl pl-9 pr-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-violet-400/60"
            />
          </form>

          <div className="flex flex-wrap items-center gap-2.5">
            {/* Project Filter */}
            <div className="flex items-center gap-1.5 bg-[#100C20] border border-violet-500/20 rounded-xl px-2.5 py-1.5">
              <FolderKanban className="w-3.5 h-3.5 text-violet-300" />
              <select
                value={projectFilter}
                onChange={(e) => setProjectFilter(e.target.value)}
                className="bg-transparent text-xs text-slate-200 focus:outline-none cursor-pointer"
                aria-label="Project filter"
              >
                <option value="all-projects" className="bg-[#100C20]">
                  All Projects
                </option>
                {availableProjects.map((p) => (
                  <option key={p} value={p} className="bg-[#100C20]">
                    {p}
                  </option>
                ))}
              </select>
            </div>

            {/* Time Window Selector */}
            <div className="flex items-center bg-[#100C20] border border-violet-500/20 rounded-xl p-0.5">
              {WINDOWS.map((w) => (
                <button
                  key={w}
                  onClick={() => setWindowVal(w)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-mono transition-colors ${
                    windowVal === w
                      ? "bg-violet-600/40 text-violet-100 font-semibold border border-violet-400/30"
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
              title={`Last updated: ${lastUpdated}`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#100C20] hover:bg-[#191330] border border-violet-500/20 text-xs text-slate-200 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-violet-300 ${loading ? "animate-spin" : ""}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>

            {/* Notifications / Alerts Bell */}
            <button
              onClick={() => setActiveTab(alertCount > 0 ? "quality" : "overview")}
              className="relative p-2 rounded-xl bg-[#100C20] hover:bg-[#191330] border border-violet-500/20 text-slate-300 transition-colors"
              title={alertCount > 0 ? `${alertCount} active alert(s)` : "No active alerts"}
            >
              <Bell className="w-4 h-4" />
              {alertCount > 0 && (
                <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-rose-500 text-[10px] font-mono font-bold text-white flex items-center justify-center">
                  {alertCount}
                </span>
              )}
            </button>

            {/* Connection Status Pill */}
            <div
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border ${
                connected
                  ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
                  : "bg-rose-500/10 text-rose-300 border-rose-500/30"
              }`}
            >
              {connected ? (
                <>
                  <Wifi className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Connected</span>
                </>
              ) : (
                <>
                  <WifiOff className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Offline</span>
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
                TraceIQ API offline ({TRACEIQ_API_URL}) — displaying preview telemetry until connected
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
              regressionRuns={regressionRuns}
              loading={loading}
              connected={connected}
              onSelectTrace={setSelectedTrace}
              onNavigateTab={setActiveTab}
            />
          )}
          {activeTab === "traces" && (
            <TracesView
              traces={traces}
              loading={loading}
              initialSearch={searchQuery}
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
