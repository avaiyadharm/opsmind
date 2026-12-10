"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Copy, Radio, ScrollText } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Card, EmptyState, ErrorState, Input, PageHeader, Select, Skeleton } from "@/components/ui/primitives";
import { subscribeLive } from "@/hooks/useLive";
import { useServerList } from "@/hooks/useServers";
import { cn, fmtTime } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Incident, LogEntry, Page } from "@/types/api";

const SEVS = ["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"];
const TONE: Record<string, "danger" | "warning" | "info" | "neutral"> = {
  CRITICAL: "danger",
  ERROR: "danger",
  WARNING: "warning",
  INFO: "info",
  DEBUG: "neutral",
};

function Logs() {
  const params = useSearchParams();
  const servers = useServerList();
  const [serverId, setServerId] = useState(params.get("server") ?? "");
  const [q, setQ] = useState(params.get("q") ?? "");
  const [sevs, setSevs] = useState<string[]>([]);
  const [minutes, setMinutes] = useState(1440);
  const [signature, setSignature] = useState<string | null>(null);
  const [live, setLive] = useState(true);
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [page, setPage] = useState(1);
  const start = new Date(Date.now() - minutes * 60_000).toISOString();
  const logs = useQuery({
    queryKey: ["logs-explorer", serverId, q, sevs, minutes, signature, page],
    queryFn: () =>
      api<Page<LogEntry>>(
        `/logs${q ? "/search" : ""}${qs({ q, server_id: serverId, severity: sevs, start: minutes ? start : undefined, signature, page, page_size: 100 })}`,
      ),
  });
  const incidents = useQuery({ queryKey: ["incidents", "for-logs"], queryFn: () => api<Page<Incident>>("/incidents?page_size=100") });
  const refetch = logs.refetch;
  useEffect(() => {
    if (!live || page !== 1) return;
    let last = 0;
    return subscribeLive((m) => {
      // throttle: at most one refresh every 5 s while live
      if ((m.type === "log.ingested" || m.type === "metrics.ingested") && Date.now() - last > 5000) {
        last = Date.now();
        refetch();
      }
    });
  }, [live, page, refetch]);

  const relatedIncident = (l: LogEntry) =>
    incidents.data?.items.find(
      (i) => i.server_id === l.server_id && Math.abs(new Date(i.detected_at).getTime() - new Date(l.timestamp).getTime()) < 10 * 60_000,
    );
  const toggle = (id: number) =>
    setOpen((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <div>
      <PageHeader
        title="Log explorer"
        description="Authorized application logs — secrets are redacted before storage. Lines with the same signature are collapsed."
        actions={
          <Button size="sm" variant={live ? "default" : "outline"} onClick={() => setLive(!live)}>
            <Radio /> {live ? "Live" : "Paused"}
          </Button>
        }
      />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <Input
            placeholder="Search messages…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            className="max-w-xs"
            aria-label="Search logs"
          />
          <Select value={serverId} onChange={(e) => setServerId(e.target.value)} aria-label="Server">
            <option value="">All servers</option>
            {servers.data?.items.map((s) => (
              <option key={s.id} value={s.id}>
                {s.hostname}
              </option>
            ))}
          </Select>
          <Select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} aria-label="Time">
            <option value={15}>15 min</option>
            <option value={60}>1 hour</option>
            <option value={1440}>24 hours</option>
            <option value={10080}>7 days</option>
            <option value={0}>All</option>
          </Select>
          <div className="flex gap-1">
            {SEVS.map((s) => (
              <button
                key={s}
                onClick={() => setSevs(sevs.includes(s) ? sevs.filter((x) => x !== s) : [...sevs, s])}
                className={cn(
                  "rounded border px-2 py-1 text-[11px] font-medium",
                  sevs.includes(s) ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground",
                )}
              >
                {s}
              </button>
            ))}
          </div>
          {signature && (
            <Badge tone="violet">
              signature {signature}{" "}
              <button onClick={() => setSignature(null)} aria-label="Clear signature">
                ×
              </button>
            </Badge>
          )}
          <span className="ml-auto text-xs text-muted-foreground">{logs.data?.total ?? 0} entries</span>
        </div>
        {logs.error && (
          <div className="p-3">
            <ErrorState error={logs.error} />
          </div>
        )}
        <div className="divide-y font-mono text-xs">
          {logs.isLoading && (
            <div className="p-3">
              <Skeleton className="h-40" />
            </div>
          )}
          {logs.data?.items.map((l) => {
            const inc = relatedIncident(l);
            const isOpen = open.has(l.id);
            return (
              <div key={l.id} className="px-3 py-1.5 hover:bg-accent/40">
                <div className="flex items-start gap-2">
                  <button onClick={() => toggle(l.id)} className="mt-0.5 text-muted-foreground" aria-label="Expand">
                    {isOpen ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
                  </button>
                  <span className="shrink-0 text-muted-foreground">{fmtTime(l.timestamp, true)}</span>
                  <Badge tone={TONE[l.severity]} className="w-[68px] justify-center">
                    {l.severity}
                  </Badge>
                  <span className="shrink-0 text-muted-foreground">{l.hostname}</span>
                  <span className="min-w-0 flex-1 break-all">{l.message}</span>
                  {l.occurrences > 1 && <Badge tone="neutral">×{l.occurrences}</Badge>}
                </div>
                {isOpen && (
                  <div className="ml-5 mt-2 space-y-1 rounded-md bg-muted/50 p-2 text-muted-foreground">
                    <div>source: {l.source}</div>
                    <div>
                      signature:{" "}
                      <button className="text-violet hover:underline" onClick={() => setSignature(l.event_signature)}>
                        {l.event_signature}
                      </button>{" "}
                      (filter all occurrences)
                    </div>
                    {inc && (
                      <div>
                        related incident:{" "}
                        <Link className="text-primary hover:underline" href={`/incidents/${inc.id}`}>
                          {inc.title}
                        </Link>
                      </div>
                    )}
                    <button
                      className="flex items-center gap-1 text-primary hover:underline"
                      onClick={() => {
                        navigator.clipboard.writeText(`${l.timestamp} ${l.severity} ${l.message}`);
                        toast.success("Copied (redacted) log line");
                      }}
                    >
                      <Copy className="size-3" /> Copy
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {logs.data?.items.length === 0 && (
          <EmptyState icon={<ScrollText />} title="No log entries">
            Agents only ship files listed in OPSMIND_AGENT_LOG_FILES.
          </EmptyState>
        )}
        {logs.data && logs.data.total > 100 && (
          <div className="flex justify-end gap-2 p-3">
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(page - 1)}>
              Newer
            </Button>
            <Button size="sm" variant="outline" disabled={page * 100 >= logs.data.total} onClick={() => setPage(page + 1)}>
              Older
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}

export default function LogsPage() {
  return (
    <Suspense>
      <Logs />
    </Suspense>
  );
}
