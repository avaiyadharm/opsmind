"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, PageHeader, SeverityBadge, Skeleton, StatusDot } from "@/components/ui/primitives";
import { fmtTime } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Incident, LogEntry, Page, Server } from "@/types/api";

function Results() {
  const q = useSearchParams().get("q") ?? "";
  const servers = useQuery({ queryKey: ["search-servers", q], queryFn: () => api<Page<Server>>(`/servers${qs({ q, page_size: 10 })}`), enabled: !!q });
  const incidents = useQuery({ queryKey: ["search-incidents", q], queryFn: () => api<Page<Incident>>(`/incidents${qs({ q, page_size: 10 })}`), enabled: !!q });
  const logs = useQuery({ queryKey: ["search-logs", q], queryFn: () => api<Page<LogEntry>>(`/logs/search${qs({ q, page_size: 10 })}`), enabled: !!q });
  return (
    <div>
      <PageHeader title={`Search: “${q}”`} />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle>Servers</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {servers.isLoading && <Skeleton className="h-10" />}
            {servers.data?.items.map((s) => (
              <Link key={s.id} href={`/servers/${s.id}`} className="flex items-center gap-2 rounded p-1.5 text-sm hover:bg-accent">
                <StatusDot status={s.status} /> {s.hostname}
              </Link>
            ))}
            {servers.data?.items.length === 0 && <EmptyState title="No servers" />}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Incidents</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            {incidents.data?.items.map((i) => (
              <Link key={i.id} href={`/incidents/${i.id}`} className="flex items-center gap-2 rounded p-1.5 text-sm hover:bg-accent">
                <SeverityBadge severity={i.severity} /> <span className="truncate">{i.title}</span>
              </Link>
            ))}
            {incidents.data?.items.length === 0 && <EmptyState title="No incidents" />}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Logs</CardTitle>
            <Link href={`/logs?q=${encodeURIComponent(q)}`} className="text-xs text-primary hover:underline">
              Open in explorer
            </Link>
          </CardHeader>
          <CardContent className="space-y-1.5 font-mono text-xs">
            {logs.data?.items.map((l) => (
              <div key={l.id}>
                <span className="text-muted-foreground">{fmtTime(l.timestamp, true)}</span> <Badge>{l.severity}</Badge> {l.message.slice(0, 140)}
              </div>
            ))}
            {logs.data?.items.length === 0 && <EmptyState title="No log matches" />}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function SearchPage() {
  return (
    <Suspense>
      <Results />
    </Suspense>
  );
}
