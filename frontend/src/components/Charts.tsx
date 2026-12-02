import React, { useState } from "react";
import { DailyCostPoint, formatMs, formatTime, formatUsd, RAGTraceRecord } from "../api/traceiq";

interface SparklineProps {
  values: number[];
  color?: string;
  height?: number;
  fallbackSeries?: number[];
}

export const Sparkline: React.FC<SparklineProps> = ({
  values,
  color = "#A78BFA",
  height = 38,
  fallbackSeries = [18, 28, 22, 34, 24, 38, 26, 32],
}) => {
  const isFallback = values.length < 2;
  const series = isFallback ? fallbackSeries : values;

  const width = 116;
  const min = Math.min(...series);
  const max = Math.max(...series);
  const range = max - min || 1;

  const coords = series.map((v, idx) => ({
    x: (idx / (series.length - 1)) * width,
    y: height - 5 - ((v - min) / range) * (height - 10),
  }));

  let pathD = `M ${coords[0].x.toFixed(1)},${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i++) {
    const p0 = coords[i];
    const p1 = coords[i + 1];
    const mx = ((p0.x + p1.x) / 2).toFixed(1);
    pathD += ` C ${mx},${p0.y.toFixed(1)} ${mx},${p1.y.toFixed(1)} ${p1.x.toFixed(1)},${p1.y.toFixed(1)}`;
  }

  const areaD = `${pathD} L ${width},${height} L 0,${height} Z`;
  const gradId = `spark-${color.replace(/[^a-zA-Z0-9]/g, "")}-${isFallback ? "fb" : "live"}`;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-10 overflow-visible">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity={isFallback ? "0.14" : "0.32"} />
          <stop offset="100%" stopColor={color} stopOpacity="0.0" />
        </linearGradient>
      </defs>
      <path d={areaD} fill={`url(#${gradId})`} />
      <path
        d={pathD}
        fill="none"
        stroke={color}
        strokeOpacity={isFallback ? 0.45 : 0.95}
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
};

interface SubMetricItem {
  label: string;
  value: string;
  dotColor: string;
}

interface SegmentedRadialGaugeProps {
  score: number | null; // 0..100
  isPreview?: boolean;
  subMetrics: SubMetricItem[];
}

function interpolateSegmentColor(ratio: number): string {
  if (ratio < 0.33) return "#B8F255";
  if (ratio < 0.58) return "#2DD4BF";
  if (ratio < 0.82) return "#38BDF8";
  return "#D946EF";
}

export const SegmentedRadialGauge: React.FC<SegmentedRadialGaugeProps> = ({
  score,
  isPreview = false,
  subMetrics,
}) => {
  const displayScore =
    score !== null && !Number.isNaN(score) ? Math.max(0, Math.min(100, score)) : 82.5;
  const totalSegments = 34;
  const litCount = Math.round((displayScore / 100) * totalSegments);

  const cx = 120;
  const cy = 114;
  const rInner = 70;
  const rOuter = 94;

  const segments = Array.from({ length: totalSegments }, (_, i) => {
    const ratio = i / (totalSegments - 1);
    const angleDeg = 180 - ratio * 180;
    const rad = (angleDeg * Math.PI) / 180;
    const x1 = cx + rInner * Math.cos(rad);
    const y1 = cy - rInner * Math.sin(rad);
    const x2 = cx + rOuter * Math.cos(rad);
    const y2 = cy - rOuter * Math.sin(rad);
    const isLit = i < litCount;
    const color = isLit ? interpolateSegmentColor(ratio) : "#221A3B";
    return { x1, y1, x2, y2, color, isLit };
  });

  return (
    <div className="flex flex-col items-center justify-between h-full">
      <div className="relative w-full max-w-[260px] flex items-center justify-center">
        <svg viewBox="0 0 240 138" className="w-full overflow-visible">
          <text x="12" y="116" className="fill-slate-500 text-[9px] font-mono">0</text>
          <text x="36" y="48" className="fill-slate-500 text-[9px] font-mono">25</text>
          <text x="120" y="12" textAnchor="middle" className="fill-slate-500 text-[9px] font-mono">50</text>
          <text x="198" y="48" className="fill-slate-500 text-[9px] font-mono">75</text>
          <text x="220" y="116" className="fill-slate-500 text-[9px] font-mono">100</text>

          {segments.map((seg, idx) => (
            <line
              key={idx}
              x1={seg.x1.toFixed(1)}
              y1={seg.y1.toFixed(1)}
              x2={seg.x2.toFixed(1)}
              y2={seg.y2.toFixed(1)}
              stroke={seg.color}
              strokeWidth="4.2"
              strokeLinecap="round"
              style={
                seg.isLit
                  ? { filter: `drop-shadow(0 0 4px ${seg.color}55)` }
                  : undefined
              }
            />
          ))}
        </svg>

        <div className="absolute bottom-2 flex flex-col items-center">
          <span className="text-3xl font-bold tracking-tight text-white font-mono">
            {displayScore.toFixed(1)}
          </span>
          <span className="text-[11px] text-slate-400 mt-0.5">
            {isPreview ? "Sample Confidence" : "Overall Score"}
          </span>
        </div>
      </div>

      <div className="w-full grid grid-cols-2 gap-x-4 gap-y-2.5 pt-4 mt-2 border-t border-violet-500/15 text-xs">
        {subMetrics.map((m) => (
          <div key={m.label} className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 min-w-0">
              <span
                className="w-2 h-2 rounded-full shrink-0"
                style={{ backgroundColor: m.dotColor }}
              />
              <span className="text-slate-400 truncate">{m.label}</span>
            </div>
            <span className="font-mono font-semibold text-slate-200">{m.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
};

interface LatencyTrendChartProps {
  traces: RAGTraceRecord[];
  onSelectTrace?: (trace: RAGTraceRecord) => void;
}

const PREVIEW_LATENCIES = [310, 290, 210, 235, 340, 225, 295, 260];

export const LatencyTrendChart: React.FC<LatencyTrendChartProps> = ({
  traces,
  onSelectTrace,
}) => {
  const ordered = [...traces].slice(0, 20).reverse();
  const isPreview = ordered.length === 0;

  const peakIdx = isPreview
    ? 4
    : ordered.reduce(
        (best, cur, idx, arr) =>
          (cur.total_latency_ms || 0) > (arr[best].total_latency_ms || 0) ? idx : best,
        0
      );

  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const activeIdx = hoveredIdx !== null ? hoveredIdx : peakIdx;

  const W = 680;
  const H = 205;
  const padL = 48;
  const padR = 18;
  const padT = 18;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const rawVals = isPreview ? PREVIEW_LATENCIES : ordered.map((t) => t.total_latency_ms || 0);
  const maxVal = Math.max(...rawVals, 100);
  const yTicks = [0, 0.33, 0.66, 1].map((r) => Math.round(maxVal * r));

  const points = rawVals.map((val, idx) => {
    const x =
      rawVals.length === 1
        ? padL + plotW / 2
        : padL + (idx / (rawVals.length - 1)) * plotW;
    const y = padT + plotH - (val / maxVal) * plotH;
    return { x, y, val, trace: isPreview ? null : ordered[idx] };
  });

  const linePath = `M ${points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" L ")}`;
  const activePt = points[activeIdx] || points[0];

  return (
    <div className="relative w-full">
      {isPreview && (
        <span className="absolute top-0 right-1 text-[10px] font-mono px-2 py-0.5 rounded-full bg-violet-500/15 text-violet-300 border border-violet-500/25">
          Preview Mode • Awaiting Live Traces
        </span>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-52 select-none">
        <defs>
          <linearGradient id="activeColGlow" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#8B5CF6" stopOpacity="0.65" />
            <stop offset="100%" stopColor="#8B5CF6" stopOpacity="0.0" />
          </linearGradient>
          <linearGradient id="lineGlowGrad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#6366F1" />
            <stop offset="50%" stopColor="#A78BFA" />
            <stop offset="100%" stopColor="#C084FC" />
          </linearGradient>
        </defs>

        {yTicks.map((val, i) => {
          const y = padT + plotH - (val / maxVal) * plotH;
          return (
            <g key={i}>
              <line
                x1={padL}
                y1={y}
                x2={W - padR}
                y2={y}
                stroke="rgba(139, 92, 246, 0.14)"
                strokeDasharray="3 4"
              />
              <text
                x={padL - 8}
                y={y + 3}
                textAnchor="end"
                className="fill-slate-500 text-[10px] font-mono"
              >
                {val >= 1000 ? `${(val / 1000).toFixed(1)}s` : `${val}ms`}
              </text>
            </g>
          );
        })}

        {activePt && (
          <rect
            x={activePt.x - 14}
            y={Math.max(padT, activePt.y - 14)}
            width="28"
            height={padT + plotH - Math.max(padT, activePt.y - 14)}
            rx="6"
            fill="url(#activeColGlow)"
          />
        )}

        <path
          d={linePath}
          fill="none"
          stroke="url(#lineGlowGrad)"
          strokeWidth="2.2"
          strokeOpacity={isPreview ? 0.65 : 1}
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {points.map((p, idx) => {
          const isErr = p.trace?.status === "error";
          const isActive = idx === activeIdx;
          return (
            <circle
              key={idx}
              cx={p.x}
              cy={p.y}
              r={isActive ? 5 : 3.5}
              fill={isErr ? "#FB7185" : "#F5F3FF"}
              stroke={isErr ? "#E11D48" : "#8B5CF6"}
              strokeWidth="2"
              className={p.trace ? "cursor-pointer" : undefined}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              onClick={() => p.trace && onSelectTrace?.(p.trace)}
            />
          );
        })}

        {!isPreview && (
          <>
            <text x={padL} y={H - 5} className="fill-slate-500 text-[10px] font-mono">
              {formatTime(ordered[0].created_at)}
            </text>
            <text x={W - padR} y={H - 5} textAnchor="end" className="fill-slate-500 text-[10px] font-mono">
              {formatTime(ordered[ordered.length - 1].created_at)}
            </text>
          </>
        )}
      </svg>

      {hoveredIdx !== null && activePt?.trace && (
        <div className="pointer-events-none absolute top-1 right-2 bg-[#130E26]/95 border border-violet-500/30 rounded-xl px-3 py-2 text-xs shadow-2xl backdrop-blur">
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <span className={activePt.trace.status === "error" ? "text-rose-400" : "text-violet-300"}>
              {formatMs(activePt.trace.total_latency_ms)}
            </span>
            <span className="text-slate-600">•</span>
            <span className="text-amber-300">{formatUsd(activePt.trace.total_cost_usd)}</span>
            <span className="text-slate-600">•</span>
            <span className="text-slate-400">{activePt.trace.model || "unknown"}</span>
          </div>
          <p className="text-slate-200 mt-1 max-w-xs truncate">{activePt.trace.query}</p>
        </div>
      )}
    </div>
  );
};

interface DailySpendChartProps {
  data: DailyCostPoint[];
}

export const DailySpendChart: React.FC<DailySpendChartProps> = ({ data }) => {
  if (!data.length) {
    return (
      <div className="h-44 flex items-center justify-center text-slate-500 text-xs border border-dashed border-violet-500/20 rounded-xl">
        No daily spend data recorded yet.
      </div>
    );
  }

  const maxCost = Math.max(...data.map((d) => d.cost_usd), 0.0001);

  return (
    <div className="h-44 flex items-end gap-3 pt-4 pb-1 px-2">
      {data.map((pt) => {
        const heightPct = Math.max(8, Math.round((pt.cost_usd / maxCost) * 100));
        return (
          <div key={pt.date} className="flex-1 flex flex-col items-center gap-1.5 group">
            <span className="text-[10px] font-mono text-slate-300 opacity-0 group-hover:opacity-100 transition-opacity">
              {formatUsd(pt.cost_usd)}
            </span>
            <div className="w-full max-w-[44px] h-28 bg-[#090614] rounded-t-lg flex items-end overflow-hidden border border-violet-500/20">
              <div
                className="w-full bg-gradient-to-t from-violet-600/80 to-fuchsia-400/90 rounded-t-md transition-all duration-300"
                style={{ height: `${heightPct}%` }}
                title={`${pt.date}: ${formatUsd(pt.cost_usd)} (${pt.requests} reqs)`}
              />
            </div>
            <span className="text-[10px] font-mono text-slate-500">{pt.date.slice(5)}</span>
          </div>
        );
      })}
    </div>
  );
};
