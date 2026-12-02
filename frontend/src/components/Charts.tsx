import React, { useState } from "react";
import { DailyCostPoint, formatMs, formatTime, formatUsd, RAGTraceRecord } from "../api/traceiq";

interface SparklineProps {
  values: number[];
  color?: string;
  height?: number;
}

export const Sparkline: React.FC<SparklineProps> = ({
  values,
  color = "#22D3EE",
  height = 32,
}) => {
  if (!values.length) {
    return (
      <div className="h-8 flex items-center text-[11px] text-slate-600 font-mono">
        No trend
      </div>
    );
  }

  const width = 120;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const pts = values.map((v, idx) => {
    const x = values.length === 1 ? width / 2 : (idx / (values.length - 1)) * width;
    const y = height - 4 - ((v - min) / range) * (height - 8);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const pathD = `M ${pts.join(" L ")}`;
  const areaD = `${pathD} L ${width},${height} L 0,${height} Z`;
  const gradId = `spark-${color.replace(/[^a-zA-Z0-9]/g, "")}`;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-8 overflow-visible">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.28" />
          <stop offset="100%" stopColor={color} stopOpacity="0.0" />
        </linearGradient>
      </defs>
      {values.length > 1 && <path d={areaD} fill={`url(#${gradId})`} />}
      <path
        d={pathD}
        fill="none"
        stroke={color}
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
};

interface QualityArcGaugeProps {
  score: number | null; // 0..1
  label?: string;
  sublabel?: string;
}

export const QualityArcGauge: React.FC<QualityArcGaugeProps> = ({
  score,
  label = "AI Health Score",
  sublabel,
}) => {
  const hasScore = score !== null && !Number.isNaN(score);
  const clamped = hasScore ? Math.max(0, Math.min(1, score)) : 0;
  const pct = Math.round(clamped * 100);

  // Semi-circle arc geometry
  const radius = 78;
  const cx = 100;
  const cy = 96;
  const circumference = Math.PI * radius; // semi-circle length
  const dashOffset = circumference * (1 - clamped);

  let accent = "#10B981"; // emerald
  let statusLabel = "Healthy";
  if (!hasScore) {
    accent = "#475569";
    statusLabel = "No Evals Yet";
  } else if (pct < 60) {
    accent = "#F43F5E";
    statusLabel = "Degraded";
  } else if (pct < 80) {
    accent = "#F59E0B";
    statusLabel = "Moderate";
  }

  return (
    <div className="flex flex-col items-center justify-center">
      <div className="relative w-52 h-32 flex items-end justify-center">
        <svg viewBox="0 0 200 112" className="w-full h-full overflow-visible">
          <defs>
            <linearGradient id="healthArcGrad" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#06B6D4" />
              <stop offset="100%" stopColor={accent} />
            </linearGradient>
          </defs>
          {/* Background track */}
          <path
            d={`M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`}
            fill="none"
            stroke="#1E293B"
            strokeWidth="12"
            strokeLinecap="round"
          />
          {/* Value arc */}
          {hasScore && (
            <path
              d={`M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`}
              fill="none"
              stroke="url(#healthArcGrad)"
              strokeWidth="12"
              strokeLinecap="round"
              strokeDasharray={circumference}
              strokeDashoffset={dashOffset}
              style={{ transition: "stroke-dashoffset 500ms ease" }}
            />
          )}
        </svg>
        <div className="absolute bottom-1 flex flex-col items-center">
          <span className="text-3xl font-semibold tracking-tight text-slate-50 font-mono">
            {hasScore ? `${pct}%` : "N/A"}
          </span>
          <span
            className="text-xs font-medium mt-0.5 px-2 py-0.5 rounded-full border"
            style={{
              color: accent,
              borderColor: `${accent}44`,
              backgroundColor: `${accent}14`,
            }}
          >
            {statusLabel}
          </span>
        </div>
      </div>
      <div className="mt-3 text-center">
        <p className="text-xs font-medium text-slate-300">{label}</p>
        {sublabel && <p className="text-[11px] text-slate-500 mt-0.5">{sublabel}</p>}
      </div>
    </div>
  );
};

interface LatencyTrendChartProps {
  traces: RAGTraceRecord[];
  onSelectTrace?: (trace: RAGTraceRecord) => void;
}

export const LatencyTrendChart: React.FC<LatencyTrendChartProps> = ({
  traces,
  onSelectTrace,
}) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  // Order chronologically left -> right
  const ordered = [...traces].slice(0, 30).reverse();

  if (ordered.length === 0) {
    return (
      <div className="h-56 flex flex-col items-center justify-center text-slate-500 text-sm border border-dashed border-slate-800 rounded-xl">
        <p>No trace requests recorded in this window yet.</p>
        <p className="text-xs text-slate-600 mt-1">
          Send queries to your RAG app or run scripts/verify_phase2.py to populate telemetry.
        </p>
      </div>
    );
  }

  const W = 680;
  const H = 210;
  const padL = 48;
  const padR = 16;
  const padT = 18;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxLat = Math.max(...ordered.map((t) => t.total_latency_ms || 0), 100);
  const yTicks = [0, 0.5, 1].map((r) => Math.round(maxLat * r));

  const points = ordered.map((t, idx) => {
    const x =
      ordered.length === 1
        ? padL + plotW / 2
        : padL + (idx / (ordered.length - 1)) * plotW;
    const y = padT + plotH - ((t.total_latency_ms || 0) / maxLat) * plotH;
    return { x, y, trace: t };
  });

  const linePath = `M ${points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" L ")}`;
  const areaPath = `${linePath} L ${points[points.length - 1].x.toFixed(1)},${padT + plotH} L ${points[0].x.toFixed(1)},${padT + plotH} Z`;

  const hovered = hoveredIdx !== null ? points[hoveredIdx] : null;

  return (
    <div className="relative w-full">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56 select-none">
        <defs>
          <linearGradient id="latTrendFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#06B6D4" stopOpacity="0.25" />
            <stop offset="100%" stopColor="#06B6D4" stopOpacity="0.0" />
          </linearGradient>
        </defs>

        {/* Horizontal grid lines */}
        {yTicks.map((val, i) => {
          const y = padT + plotH - (val / maxLat) * plotH;
          return (
            <g key={i}>
              <line
                x1={padL}
                y1={y}
                x2={W - padR}
                y2={y}
                stroke="#1E293B"
                strokeDasharray="3 3"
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

        {/* Area & Line */}
        {points.length > 1 && <path d={areaPath} fill="url(#latTrendFill)" />}
        <path
          d={linePath}
          fill="none"
          stroke="#22D3EE"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {/* Points */}
        {points.map((p, idx) => {
          const isErr = p.trace.status === "error";
          const isHov = hoveredIdx === idx;
          return (
            <g key={p.trace.trace_id}>
              <circle
                cx={p.x}
                cy={p.y}
                r={isHov ? 5.5 : 3.5}
                fill={isErr ? "#F43F5E" : "#22D3EE"}
                stroke="#090B10"
                strokeWidth="1.5"
                className="cursor-pointer transition-all"
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
                onClick={() => onSelectTrace?.(p.trace)}
              />
            </g>
          );
        })}

        {/* X-axis start/end timestamps */}
        <text x={padL} y={H - 6} className="fill-slate-500 text-[10px] font-mono">
          {formatTime(ordered[0].created_at)}
        </text>
        <text x={W - padR} y={H - 6} textAnchor="end" className="fill-slate-500 text-[10px] font-mono">
          {formatTime(ordered[ordered.length - 1].created_at)}
        </text>
      </svg>

      {/* Tooltip */}
      {hovered && (
        <div
          className="pointer-events-none absolute top-2 right-3 bg-[#0D111A]/95 border border-slate-700/80 rounded-lg px-3 py-2 text-xs shadow-xl backdrop-blur"
        >
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <span className={hovered.trace.status === "error" ? "text-rose-400" : "text-cyan-400"}>
              {formatMs(hovered.trace.total_latency_ms)}
            </span>
            <span className="text-slate-500">•</span>
            <span className="text-amber-300">{formatUsd(hovered.trace.total_cost_usd)}</span>
            <span className="text-slate-500">•</span>
            <span className="text-slate-400">{hovered.trace.model || "unknown"}</span>
          </div>
          <p className="text-slate-300 mt-1 max-w-xs truncate">{hovered.trace.query}</p>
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
      <div className="h-44 flex items-center justify-center text-slate-500 text-xs border border-dashed border-slate-800 rounded-xl">
        No daily spend data recorded yet.
      </div>
    );
  }

  const maxCost = Math.max(...data.map((d) => d.cost_usd), 0.0001);

  return (
    <div className="h-44 flex items-end gap-3 pt-4 pb-1 px-2">
      {data.map((pt) => {
        const heightPct = Math.max(6, Math.round((pt.cost_usd / maxCost) * 100));
        return (
          <div key={pt.date} className="flex-1 flex flex-col items-center gap-1.5 group">
            <span className="text-[10px] font-mono text-slate-400 opacity-0 group-hover:opacity-100 transition-opacity">
              {formatUsd(pt.cost_usd)}
            </span>
            <div className="w-full max-w-[44px] h-28 bg-slate-900/80 rounded-t-md flex items-end overflow-hidden border border-slate-800/60">
              <div
                className="w-full bg-gradient-to-t from-amber-500/80 to-amber-300/90 rounded-t-sm transition-all duration-300"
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
