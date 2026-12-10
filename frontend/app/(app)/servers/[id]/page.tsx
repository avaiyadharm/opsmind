"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Radio } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";

import { MetricChart, SERIES_COLORS } from "@/components/charts/metric-chart";
import { TimeRangePicker, useRangeParams } from "@/components/layout/time-range";
import { Button } from "@/components/ui/button";
import {
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  PageHeader,
  SeverityBadge,
  SimBadge,
  Skeleton,
  StatusDot,
  STATUS_TONE,
  Table,
  Td,
  Th,
} from "@/components/ui/primitives";
import { useServerSeries } from "@/hooks/useSeries";
import { fmtDuration, fmtPct, fmtTime, timeAgo } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Incident, LogEntry, Page, Process, Server } from "@/types/api";

const SEV_COLOR: Record<string, string> = {
  CRITICAL: "text-danger",
  ERROR: "text-danger",
  WARNING: "text-warning",
  INFO: "text-muted-foreground",
  DEBUG: "text-muted-foreground",
};

export default function ServerDetail() {
  const { id } = useParams<{ id: string }>();
  const range = useRangeParams();
  const [live, setLive] = useState(true);
  const server = useQuery({ queryKey: ["servers", id], queryFn: () => api<Server>(`/servers/${id}`), refetchInterval: 10_000 });
  const health = useQuery({
    queryKey: ["health", id],
    queryFn: () => api<{ health_score: number; checks: Record<string, unknown> }>(`/servers/${id}/health`),
    refetchInterval: 15_000,
  });
  const { data, history } = useServerSeries(id, range, live);
  const forecast = useQuery({
    queryKey: ["forecast", id],
    queryFn: () => api<{ points: { t: string; value: number }[]; method: string | null; note: string }>(`/ml/forecasts${qs({ server_id: id })}`),
    refetchInterval: 30_000,
  });
  const procs = useQuery({ queryKey: ["procs", id], queryFn: () => api<Page<Process>>(`/servers/${id}/processes?page_size=10`), refetchInterval: 15_000 });
  const logs = useQuery({ queryKey: ["logs", id], queryFn: () => api<Page<LogEntry>>(`/logs${qs({ server_id: id, page_size: 8 })}`), refetchInterval: 15_000 });
  const incidents = useQuery({
    queryKey: ["incidents", "server", id],
    queryFn: () => api<Page<Incident>>(`/incidents${qs({ server_id: id, page_size: 10 })}`),
  });

  const cpuData = useMemo(() => {
    const fc = forecast.data?.points ?? [];
    if (!fc.length) return data;
    const last = data[data.length - 1];
    return [
      ...data.map((d) => ({ ...d, forecast: null as number | null })),
      ...(last ? [{ ...last, forecast: last.cpu }] : []),
      ...fc.map((f) => ({ t: f.t, forecast: f.value })),
    ];
  }, [data, forecast.data]);
  const s = server.data;
  if (server.error) return <ErrorState error={server.error} />;

  return (
    <div>
      <Link href="/servers" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-3" /> Servers
      </Link>
      <PageHeader
        title={s?.hostname ?? "…"}
        description={s ? `${s.operating_system ?? "unknown OS"} · ${s.kernel_version ?? ""} · ${s.architecture ?? ""}` : undefined}
        actions={
          <>
            <Button variant={live ? "default" : "outline"} size="sm" onClick={() => setLive(!live)} aria-pressed={live}>
              <Radio /> {live ? "Real-time on" : "Real-time off"}
            </Button>
            <TimeRangePicker />
          </>
        }
      />
      {s && (
        <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
          <span className="flex items-center gap-1.5 capitalize">
            <StatusDot status={s.status} /> {s.status}
          </span>
          <span className="text-muted-foreground">· last seen {timeAgo(s.last_seen)}</span>
          <span className="text-muted-foreground">· agent {s.agent_version ?? "—"}</span>
          {s.is_simulated && <SimBadge />}
          {health.data && (
            <Badge tone={health.data.health_score >= 80 ? "success" : health.data.health_score >= 50 ? "warning" : "danger"}>
              health {health.data.health_score}
            </Badge>
          )}
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>CPU utilization</CardTitle>
            <span className="text-xs text-muted-foreground">dashed = forecast ({forecast.data?.method ?? "n/a"}), not an observation</span>
          </CardHeader>
          <CardContent>
            {history.isLoading ? (
              <Skeleton className="h-[220px]" />
            ) : (
              <MetricChart
                data={cpuData}
                anomalies
                brush
                series={[
                  { key: "cpu", label: "CPU (observed)", color: SERIES_COLORS.cpu },
                  { key: "forecast", label: "Forecast", color: SERIES_COLORS.forecast, dashed: true },
                ]}
              />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Memory</CardTitle>
          </CardHeader>
          <CardContent>
            {history.isLoading ? (
              <Skeleton className="h-[220px]" />
            ) : (
              <MetricChart data={data} brush series={[{ key: "memory", label: "Memory", color: SERIES_COLORS.memory }]} />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Network throughput</CardTitle>
          </CardHeader>
          <CardContent>
            <MetricChart
              data={data}
              unit="bytes"
              series={[
                { key: "net_recv", label: "Received", color: SERIES_COLORS.net_recv },
                { key: "net_sent", label: "Sent", color: SERIES_COLORS.net_sent },
              ]}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Disk utilization & load</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 md:grid-cols-2">
            <MetricChart data={data} height={180} series={[{ key: "disk", label: "Disk", color: SERIES_COLORS.disk }]} />
            <MetricChart data={data} height={180} unit="" series={[{ key: "load", label: "Load (1m)", color: SERIES_COLORS.load }]} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Per-core CPU</CardTitle>
            <span className="text-xs text-muted-foreground">latest sample · {s?.latest?.cores ?? "?"} logical cores</span>
          </CardHeader>
          <CardContent>
            {s?.latest?.per_core?.length ? (
              <div className="h-[180px]">
                <ResponsiveContainer>
                  <BarChart data={s.latest.per_core.map((v, i) => ({ core: `${i}`, v }))}>
                    <XAxis dataKey="core" tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} width={30} />
                    <RTooltip
                      contentStyle={{ background: "hsl(var(--panel))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }}
                      formatter={(v) => [`${Number(v).toFixed(1)}%`, "CPU"]}
                    />
                    <Bar dataKey="v" fill="hsl(var(--primary))" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <EmptyState title="No per-core data" />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Top processes</CardTitle>
            <Link href={`/processes?server=${id}`} className="text-xs text-primary hover:underline">
              Process explorer
            </Link>
          </CardHeader>
          <Table>
            <thead>
              <tr>
                <Th>PID</Th>
                <Th>Name</Th>
                <Th>CPU</Th>
                <Th>Mem</Th>
                <Th>Threads</Th>
                <Th>Uptime</Th>
              </tr>
            </thead>
            <tbody>
              {procs.data?.items.map((p) => (
                <tr key={p.pid}>
                  <Td className="font-mono text-xs">{p.pid}</Td>
                  <Td className="font-medium">{p.process_name}</Td>
                  <Td className="tabular">{fmtPct(p.cpu_usage)}</Td>
                  <Td className="tabular">{fmtPct(p.memory_usage)}</Td>
                  <Td>{p.thread_count}</Td>
                  <Td className="text-muted-foreground">{fmtDuration(p.running_seconds)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          {procs.data?.items.length === 0 && <EmptyState title="No process snapshot yet" />}
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Recent logs</CardTitle>
            <Link href={`/logs?server=${id}`} className="text-xs text-primary hover:underline">
              Log explorer
            </Link>
          </CardHeader>
          <CardContent className="space-y-1 font-mono text-xs">
            {logs.data?.items.map((l) => (
              <div key={l.id} className="flex gap-2">
                <span className="shrink-0 text-muted-foreground">{fmtTime(l.timestamp)}</span>
                <span className={`w-16 shrink-0 ${SEV_COLOR[l.severity]}`}>{l.severity}</span>
                <span className="truncate">{l.message}</span>
              </div>
            ))}
            {logs.data?.items.length === 0 && <EmptyState title="No logs collected">Configure OPSMIND_AGENT_LOG_FILES on the agent.</EmptyState>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Incidents & historical anomalies</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 pt-2">
            {incidents.data?.items.map((i) => (
              <Link key={i.id} href={`/incidents/${i.id}`} className="flex items-center gap-2 rounded-md p-2 hover:bg-accent">
                <SeverityBadge severity={i.severity} />
                <span className="flex-1 truncate text-sm">{i.title}</span>
                <Badge tone={STATUS_TONE[i.status]} className="capitalize">
                  {i.status}
                </Badge>
                <span className="text-xs text-muted-foreground">{timeAgo(i.detected_at)}</span>
              </Link>
            ))}
            {incidents.data?.items.length === 0 && <EmptyState title="No incidents for this server" />}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
