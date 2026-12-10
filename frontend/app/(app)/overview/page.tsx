"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, AlertTriangle, Cpu, HeartPulse, MemoryStick, Server, ServerOff } from "lucide-react";
import Link from "next/link";

import { MetricChart, SERIES_COLORS } from "@/components/charts/metric-chart";
import { TimeRangePicker, useRangeParams } from "@/components/layout/time-range";
import {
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
  Stat,
  StatusDot,
  STATUS_TONE,
  Badge,
} from "@/components/ui/primitives";
import { fmtPct, fmtTime, timeAgo } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Page, Server as ServerT, Severity } from "@/types/api";

interface Summary {
  servers: { total: number; online: number; offline: number; simulated: number };
  incidents: { active: number; by_severity: Record<string, number> };
  averages: { cpu: number | null; memory: number | null; disk: number | null };
  health_score: number;
  recent_incidents: { id: string; title: string; severity: Severity; status: string; hostname: string | null; detected_at: string; is_simulated: boolean }[];
  anomaly_timeline: { t: string; severity: Severity; title: string; id: string }[];
  series: Record<string, unknown>[];
  bucket_seconds: number;
  detector: string;
}

export default function OverviewPage() {
  const range = useRangeParams();
  const minutes = "minutes" in range ? Number(range.minutes) : 60;
  const summary = useQuery({ queryKey: ["summary", minutes], queryFn: () => api<Summary>(`/dashboard/summary${qs({ minutes })}`), refetchInterval: 15_000 });
  const servers = useQuery({ queryKey: ["servers", "overview"], queryFn: () => api<Page<ServerT>>("/servers?page_size=12"), refetchInterval: 15_000 });
  const s = summary.data;

  return (
    <div>
      <PageHeader title="Infrastructure overview" description="Fleet health, active incidents and resource utilization" actions={<TimeRangePicker />} />
      {summary.error ? (
        <ErrorState error={summary.error} onRetry={() => summary.refetch()} />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            {!s ? (
              Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-[92px]" />)
            ) : (
              <>
                <Stat label="Servers" value={s.servers.total} icon={<Server />} sub={s.servers.simulated ? `${s.servers.simulated} simulated` : "registered"} />
                <Stat label="Online" value={s.servers.online} icon={<Activity />} tone="success" />
                <Stat label="Offline" value={s.servers.offline} icon={<ServerOff />} tone={s.servers.offline ? "danger" : undefined} />
                <Stat
                  label="Active incidents"
                  value={s.incidents.active}
                  icon={<AlertTriangle />}
                  tone={s.incidents.active ? "warning" : undefined}
                  sub={
                    Object.entries(s.incidents.by_severity)
                      .map(([k, v]) => `${v} ${k}`)
                      .join(" · ") || "none"
                  }
                />
                <Stat
                  label="Avg CPU / Memory (5m)"
                  value={
                    <span className="text-xl">
                      {fmtPct(s.averages.cpu, 0)} / {fmtPct(s.averages.memory, 0)}
                    </span>
                  }
                  icon={<Cpu />}
                />
                <Stat
                  label="Health score"
                  value={s.health_score}
                  icon={<HeartPulse />}
                  tone={s.health_score >= 80 ? "success" : s.health_score >= 50 ? "warning" : "danger"}
                  sub="heuristic, 0–100"
                />
              </>
            )}
          </div>

          <div className="mt-4 grid gap-4 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader>
                <CardTitle>Fleet resource utilization</CardTitle>
                <span className="text-xs text-muted-foreground">avg across servers · {s ? `${s.bucket_seconds}s buckets` : ""}</span>
              </CardHeader>
              <CardContent>
                {!s ? (
                  <Skeleton className="h-[240px]" />
                ) : s.series.length ? (
                  <MetricChart
                    data={s.series}
                    height={240}
                    anomalies
                    series={[
                      { key: "cpu", label: "CPU", color: SERIES_COLORS.cpu },
                      { key: "memory", label: "Memory", color: SERIES_COLORS.memory },
                      { key: "disk", label: "Disk", color: SERIES_COLORS.disk },
                    ]}
                  />
                ) : (
                  <EmptyState icon={<MemoryStick />} title="No telemetry yet">
                    Install an agent or start simulation mode (scripts/simulate.py).
                  </EmptyState>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Recent incidents</CardTitle>
                <Link href="/incidents" className="text-xs text-primary hover:underline">
                  View all
                </Link>
              </CardHeader>
              <CardContent className="space-y-1 pt-2">
                {!s ? (
                  <Skeleton className="h-48" />
                ) : s.recent_incidents.length === 0 ? (
                  <EmptyState title="No incidents">Anomalies detected by the ML engine will appear here.</EmptyState>
                ) : (
                  s.recent_incidents.map((i) => (
                    <Link key={i.id} href={`/incidents/${i.id}`} className="flex items-start gap-2 rounded-md p-2 hover:bg-accent">
                      <SeverityBadge severity={i.severity} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm">{i.title}</p>
                        <p className="text-xs text-muted-foreground">
                          {timeAgo(i.detected_at)} ·{" "}
                          <Badge tone={STATUS_TONE[i.status]} className="capitalize">
                            {i.status}
                          </Badge>{" "}
                          {i.is_simulated && <SimBadge />}
                        </p>
                      </div>
                    </Link>
                  ))
                )}
              </CardContent>
            </Card>
          </div>

          <div className="mt-4 grid gap-4 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader>
                <CardTitle>Server status</CardTitle>
                <Link href="/servers" className="text-xs text-primary hover:underline">
                  All servers
                </Link>
              </CardHeader>
              <CardContent className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {servers.isLoading && <Skeleton className="h-20" />}
                {servers.data?.items.map((sv) => (
                  <Link key={sv.id} href={`/servers/${sv.id}`} className="rounded-md border p-3 transition-colors hover:bg-accent">
                    <div className="flex items-center gap-2">
                      <StatusDot status={sv.status} />
                      <span className="truncate text-sm font-medium">{sv.hostname}</span>
                      {sv.is_simulated && <SimBadge />}
                      {sv.active_incidents > 0 && (
                        <Badge tone="danger" className="ml-auto">
                          {sv.active_incidents}
                        </Badge>
                      )}
                    </div>
                    <div className="mt-2 grid grid-cols-3 gap-1 text-xs text-muted-foreground tabular">
                      <span>CPU {fmtPct(sv.latest?.cpu, 0)}</span>
                      <span>Mem {fmtPct(sv.latest?.memory, 0)}</span>
                      <span>Disk {fmtPct(sv.latest?.disk, 0)}</span>
                    </div>
                  </Link>
                ))}
                {servers.data && servers.data.items.length === 0 && <EmptyState title="No servers registered" />}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Anomaly timeline</CardTitle>
                <span className="text-xs text-muted-foreground">detector: {s?.detector ?? "…"}</span>
              </CardHeader>
              <CardContent className="pt-2">
                {s && s.anomaly_timeline.length === 0 && <EmptyState title="No anomalies in range" />}
                <ol className="relative ml-2 border-l">
                  {s?.anomaly_timeline
                    .slice(-10)
                    .reverse()
                    .map((a) => (
                      <li key={a.id} className="mb-3 ml-4">
                        <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full border-2 border-background bg-danger" />
                        <Link href={`/incidents/${a.id}`} className="text-sm hover:underline">
                          {a.title}
                        </Link>
                        <p className="text-xs text-muted-foreground">
                          {fmtTime(a.t, true)} · <span className="capitalize">{a.severity}</span>
                        </p>
                      </li>
                    ))}
                </ol>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
