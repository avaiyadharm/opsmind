"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowDownUp, ServerOff } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Meter,
  PageHeader,
  Select,
  SimBadge,
  Skeleton,
  StatusDot,
  Table,
  Td,
  Th,
} from "@/components/ui/primitives";
import { timeAgo } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Page, Server } from "@/types/api";

export default function ServersPage() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("hostname");
  const [page, setPage] = useState(1);
  const servers = useQuery({
    queryKey: ["servers", q, status, sort, page],
    queryFn: () => api<Page<Server>>(`/servers${qs({ q, status, sort, page, page_size: 25 })}`),
    refetchInterval: 10_000,
  });
  const toggleSort = (k: string) => setSort(sort === k ? `-${k}` : k);

  return (
    <div>
      <PageHeader title="Servers" description="Registered hosts and their latest telemetry" />
      <Card>
        <div className="flex flex-wrap gap-2 border-b p-3">
          <Input
            placeholder="Search hostname or OS…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            className="max-w-xs"
            aria-label="Search servers"
          />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status filter">
            <option value="">All statuses</option>
            <option value="online">Online</option>
            <option value="offline">Offline</option>
          </Select>
        </div>
        {servers.error ? (
          <div className="p-4">
            <ErrorState error={servers.error} />
          </div>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>
                  <button className="flex items-center gap-1" onClick={() => toggleSort("hostname")}>
                    Hostname <ArrowDownUp className="size-3" />
                  </button>
                </Th>
                <Th>OS</Th>
                <Th>Agent</Th>
                <Th>
                  <button className="flex items-center gap-1" onClick={() => toggleSort("status")}>
                    Status <ArrowDownUp className="size-3" />
                  </button>
                </Th>
                <Th>
                  <button className="flex items-center gap-1" onClick={() => toggleSort("last_seen")}>
                    Last heartbeat <ArrowDownUp className="size-3" />
                  </button>
                </Th>
                <Th>CPU</Th>
                <Th>Memory</Th>
                <Th>Disk</Th>
                <Th>Incidents</Th>
              </tr>
            </thead>
            <tbody>
              {servers.isLoading &&
                Array.from({ length: 4 }).map((_, i) => (
                  <tr key={i}>
                    <Td colSpan={9}>
                      <Skeleton className="h-5" />
                    </Td>
                  </tr>
                ))}
              {servers.data?.items.map((s) => (
                <tr key={s.id} className="hover:bg-accent/50">
                  <Td>
                    <Link href={`/servers/${s.id}`} className="flex items-center gap-2 font-medium hover:underline">
                      {s.hostname} {s.is_simulated && <SimBadge />}
                    </Link>
                  </Td>
                  <Td className="text-muted-foreground">
                    {s.operating_system ?? "—"} <span className="text-xs">{s.architecture}</span>
                  </Td>
                  <Td className="font-mono text-xs">{s.agent_version ?? "—"}</Td>
                  <Td>
                    <span className="flex items-center gap-1.5 capitalize">
                      <StatusDot status={s.status} /> {s.status}
                    </span>
                  </Td>
                  <Td className="text-muted-foreground">{timeAgo(s.last_seen)}</Td>
                  <Td>
                    <Meter value={s.latest?.cpu} />
                  </Td>
                  <Td>
                    <Meter value={s.latest?.memory} />
                  </Td>
                  <Td>
                    <Meter value={s.latest?.disk} />
                  </Td>
                  <Td>{s.active_incidents ? <Badge tone="danger">{s.active_incidents} active</Badge> : <span className="text-muted-foreground">—</span>}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        {servers.data && servers.data.items.length === 0 && (
          <EmptyState icon={<ServerOff />} title="No servers match">
            Register an agent with your organization&apos;s enrollment key (Settings → Agents).
          </EmptyState>
        )}
        {servers.data && servers.data.total > 25 && (
          <div className="flex items-center justify-end gap-2 p-3 text-xs text-muted-foreground">
            Page {page} of {Math.ceil(servers.data.total / 25)}
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(page - 1)}>
              Prev
            </Button>
            <Button size="sm" variant="outline" disabled={page * 25 >= servers.data.total} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}
