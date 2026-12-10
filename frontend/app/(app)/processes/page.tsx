"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowDownUp, Lock } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, EmptyState, Input, PageHeader, Select, Skeleton, Table, Td, Th, Badge } from "@/components/ui/primitives";
import { useServerList } from "@/hooks/useServers";
import { fmtDuration, fmtPct, fmtTime } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Page, Process } from "@/types/api";

const COLS = [
  ["pid", "PID"],
  ["process_name", "Name"],
  ["cpu_usage", "CPU %"],
  ["memory_usage", "Memory %"],
  ["thread_count", "Threads"],
  ["running_seconds", "Running"],
] as const;

function Processes() {
  const params = useSearchParams();
  const servers = useServerList();
  const [serverId, setServerId] = useState(params.get("server") ?? "");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("-cpu_usage");
  const [page, setPage] = useState(1);
  useEffect(() => {
    if (!serverId && servers.data?.items.length) setServerId(servers.data.items[0].id);
  }, [servers.data, serverId]);
  const procs = useQuery({
    queryKey: ["processes", serverId, q, sort, page],
    enabled: !!serverId,
    queryFn: () => api<Page<Process>>(`/servers/${serverId}/processes${qs({ q, sort, page, page_size: 50 })}`),
    refetchInterval: 15_000,
  });
  return (
    <div>
      <PageHeader
        title="Process explorer"
        description="Latest process snapshot reported by the agent (top processes by CPU and memory). Read-only."
        actions={
          <Badge tone="neutral">
            <Lock className="size-3" /> read-only
          </Badge>
        }
      />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          <Select
            value={serverId}
            onChange={(e) => {
              setServerId(e.target.value);
              setPage(1);
            }}
            aria-label="Server"
          >
            {servers.data?.items.map((s) => (
              <option key={s.id} value={s.id}>
                {s.hostname}
              </option>
            ))}
          </Select>
          <Input
            placeholder="Filter by process name…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            className="max-w-xs"
          />
          {procs.data?.items[0] && <span className="ml-auto text-xs text-muted-foreground">snapshot {fmtTime(procs.data.items[0].timestamp, true)}</span>}
        </div>
        <Table>
          <thead>
            <tr>
              {COLS.map(([k, label]) => (
                <Th key={k}>
                  <button className="flex items-center gap-1" onClick={() => setSort(sort === `-${k}` ? k : `-${k}`)}>
                    {label} <ArrowDownUp className="size-3" />
                  </button>
                </Th>
              ))}
              <Th>Parent</Th>
              <Th>Status</Th>
            </tr>
          </thead>
          <tbody>
            {procs.isLoading && (
              <tr>
                <Td colSpan={8}>
                  <Skeleton className="h-5" />
                </Td>
              </tr>
            )}
            {procs.data?.items.map((p) => (
              <tr key={p.pid} className="hover:bg-accent/50">
                <Td className="font-mono text-xs">{p.pid}</Td>
                <Td className="font-medium">{p.process_name}</Td>
                <Td className="tabular">{fmtPct(p.cpu_usage)}</Td>
                <Td className="tabular">{fmtPct(p.memory_usage, 2)}</Td>
                <Td className="tabular">{p.thread_count ?? "—"}</Td>
                <Td className="text-muted-foreground">{fmtDuration(p.running_seconds)}</Td>
                <Td className="font-mono text-xs text-muted-foreground">{p.parent_pid ?? "—"}</Td>
                <Td>
                  <Badge tone={p.status === "running" ? "success" : "neutral"}>{p.status ?? "?"}</Badge>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        {procs.data?.items.length === 0 && <EmptyState title="No processes in the latest snapshot" />}
        {procs.data && procs.data.total > 50 && (
          <div className="flex justify-end gap-2 p-3">
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(page - 1)}>
              Prev
            </Button>
            <Button size="sm" variant="outline" disabled={page * 50 >= procs.data.total} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}

export default function ProcessesPage() {
  return (
    <Suspense>
      <Processes />
    </Suspense>
  );
}
