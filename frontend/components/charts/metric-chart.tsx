"use client";

import { useId } from "react";
import { Area, AreaChart, Brush, CartesianGrid, Line, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { fmtBytesRate, fmtTime } from "@/lib/utils";

export const SERIES_COLORS = {
  cpu: "hsl(var(--primary))",
  memory: "hsl(var(--violet))",
  disk: "hsl(var(--warning))",
  net_recv: "hsl(var(--info))",
  net_sent: "hsl(var(--success))",
  load: "hsl(var(--primary))",
  processes: "hsl(var(--violet))",
  forecast: "hsl(var(--muted-foreground))",
} as const;

export interface Series {
  key: string;
  label: string;
  color?: string;
  dashed?: boolean;
}

interface Props {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any[];
  series: Series[];
  unit?: "%" | "bytes" | "";
  height?: number;
  domain?: [number | "auto", number | "auto"];
  brush?: boolean;
  anomalies?: boolean;
  withDate?: boolean;
}

export function MetricChart({ data, series, unit = "%", height = 220, domain, brush, anomalies, withDate }: Props) {
  const gradientPrefix = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const fmt = (v: number) => (unit === "bytes" ? fmtBytesRate(v) : unit === "%" ? `${Math.round(v)}%` : `${Math.round(v * 10) / 10}`);
  const yDomain = domain ?? (unit === "%" ? [0, 100] : [0, "auto"]);
  const first = series[0]?.key;
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 6, right: 8, left: -8, bottom: 0 }}>
          <defs>
            {series.map((s) => (
              <linearGradient key={s.key} id={`${gradientPrefix}-${s.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={s.color ?? "hsl(var(--primary))"} stopOpacity={0.15} />
                <stop offset="100%" stopColor={s.color ?? "hsl(var(--primary))"} stopOpacity={0} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid stroke="hsl(var(--chart-grid))" vertical={false} />
          <XAxis
            dataKey="t"
            tickFormatter={(v) => fmtTime(v, withDate)}
            tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
            axisLine={false}
            tickLine={false}
            minTickGap={40}
          />
          <YAxis
            domain={yDomain}
            tickFormatter={fmt}
            tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
            axisLine={false}
            tickLine={false}
            width={unit === "bytes" ? 70 : 44}
          />
          <Tooltip
            contentStyle={{ background: "hsl(var(--panel))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }}
            labelFormatter={(v) => fmtTime(v as string, true)}
            formatter={(v, name) => [v == null ? "—" : fmt(Number(v)), name]}
          />
          {series.map((s) =>
            s.dashed ? (
              <Line
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={s.color}
                strokeDasharray="5 4"
                dot={false}
                strokeWidth={1.5}
                isAnimationActive={false}
              />
            ) : (
              <Area
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={s.color}
                fill={`url(#${gradientPrefix}-${s.key})`}
                strokeWidth={1.6}
                dot={false}
                isAnimationActive={false}
              />
            ),
          )}
          {anomalies &&
            first &&
            data
              .filter((d) => d.anomaly && Number.isFinite(d[first]))
              .map((d, i) => <ReferenceDot key={i} x={d.t as string} y={d[first] as number} r={3} fill="hsl(var(--danger))" stroke="none" />)}
          {brush && data.length > 20 && (
            <Brush dataKey="t" height={18} stroke="hsl(var(--border))" fill="hsl(var(--panel))" tickFormatter={() => ""} travellerWidth={8} />
          )}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
