// 内嵌运动学双轴折线图：左轴车速 km/h，右轴 TTC s / 相对距离 m
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity } from "lucide-react";
import type { ChartPayload } from "../types";
import { PRIORITY_STYLE } from "../lib/format";

interface Props {
  chart: ChartPayload;
}

export default function KinematicsChart({ chart }: Props) {
  const { series, title, trip_id, scenario_tag, takeover_level, annotations, summary } = chart;
  const times = series?.time_s || [];
  const data = times.map((t, i) => ({
    t,
    speed: series.speed_kmh?.[i] ?? null,
    dist: series.rel_dist_m?.[i] ?? null,
    ttc: series.ttc_s?.[i] ?? null,
  }));

  const levelStyle = takeover_level ? PRIORITY_STYLE[takeover_level] || PRIORITY_STYLE.P3 : "";

  return (
    <div className="my-3 overflow-hidden rounded-xl border border-cockpit-700 bg-cockpit-900">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cockpit-700 bg-cockpit-850 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Activity size={15} className="text-accent" />
          <span className="text-sm font-medium text-slate-100">{title || `${trip_id} 运动学曲线`}</span>
          {takeover_level && (
            <span className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold ${levelStyle}`}>
              {takeover_level}
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-400">
          {scenario_tag && <span>场景：{scenario_tag}</span>}
          {summary?.min_ttc_s !== undefined && (
            <span>
              min TTC <span className="font-mono text-danger">{summary.min_ttc_s}s</span>
            </span>
          )}
        </div>
      </div>

      <div className="px-2 pb-2 pt-3">
        <div className="mb-1 flex flex-wrap items-center justify-center gap-4 text-[11px] text-slate-400">
          <span className="flex items-center gap-1.5">
            <i className="inline-block h-0.5 w-4 bg-accent" /> 车速 (km/h)
          </span>
          <span className="flex items-center gap-1.5">
            <i className="inline-block h-0.5 w-4 bg-danger" /> TTC (s)
          </span>
          <span className="flex items-center gap-1.5">
            <i className="inline-block h-0.5 w-4 bg-warn" /> 相对距离 (m)
          </span>
        </div>
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data} margin={{ top: 8, right: 12, left: -6, bottom: 4 }}>
            <CartesianGrid stroke="#1c2a40" strokeDasharray="3 3" />
            <XAxis
              dataKey="t"
              tick={{ fill: "#7f93ad", fontSize: 11 }}
              stroke="#283a55"
              tickFormatter={(v) => `${v}s`}
              minTickGap={28}
            />
            <YAxis
              yAxisId="left"
              tick={{ fill: "#7f93ad", fontSize: 11 }}
              stroke="#283a55"
              domain={[0, "auto"]}
              width={40}
            />
            <YAxis
              yAxisId="right"
              orientation="right"
              tick={{ fill: "#7f93ad", fontSize: 11 }}
              stroke="#283a55"
              domain={[0, "auto"]}
              width={40}
            />
            <Tooltip
              contentStyle={{
                background: "#0b111c",
                border: "1px solid #283a55",
                borderRadius: 8,
                fontSize: 12,
              }}
              labelStyle={{ color: "#cbd5e1" }}
              labelFormatter={(v) => `t = ${v} s`}
              formatter={(value: any, name: string) => {
                if (value === null || value === undefined) return ["-", name];
                const map: Record<string, [string, string]> = {
                  speed: ["车速", " km/h"],
                  ttc: ["TTC", " s"],
                  dist: ["相对距离", " m"],
                };
                const [label, unit] = map[name] || [name, ""];
                return [`${value}${unit}`, label];
              }}
            />
            {(annotations || []).map((a, idx) => (
              <ReferenceLine
                key={idx}
                x={a.t}
                yAxisId="left"
                stroke="#f43f5e"
                strokeDasharray="4 4"
                label={{ value: a.label, fill: "#fb7185", fontSize: 10, position: "insideTopRight" }}
              />
            ))}
            <Line
              yAxisId="left"
              type="monotone"
              dataKey="speed"
              stroke="#22d3ee"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
              connectNulls
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="ttc"
              stroke="#f43f5e"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
              connectNulls
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="dist"
              stroke="#f59e0b"
              strokeWidth={1.6}
              strokeDasharray="5 3"
              dot={false}
              isAnimationActive={false}
              connectNulls
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
