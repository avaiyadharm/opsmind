"use client";

import { useQuery } from "@tanstack/react-query";
import { Siren } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Input,
  PageHeader,
  Select,
  SeverityBadge,
  SimBadge,
  Skeleton,
  STATUS_TONE,
  Table,
  Td,
  Th,
} from "@/components/ui/primitives";
import { fmtTime, timeAgo } from "@/lib/utils";
import { api, qs } from "@/services/api";
import type { Incident, Page } from "@/types/api";

export default function IncidentsPage() {
  const [status, setStatus] = useState("active");
  const [severity, setSeverity] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("-detected_at");
  const [page, setPage] = useState(1);
  const statuses = status === "active" ? ["open", "acknowledged", "investigating"] : status ? [status] : undefined;
  const data = useQuery({
    queryKey: ["incidents", status, severity, q, sort, page],
    queryFn: () => api<Page<Incident>>(`/incidents${qs({ status: statuses, severity: severity ? [severity] : undefined, q, sort, page, page_size: 25 })}`),
  });
  return (
    <div>
      <PageHeader title="Incidents" description="Created automatically from confirmed anomalies and alert rules; related events are grouped." />
      <Card>
        <div className="flex flex-wrap gap-2 border-b p-3">
          <Input
            placeholder="Search titles…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            className="max-w-xs"
            aria-label="Search incidents"
          />
          <Select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            aria-label="Status"
          >
            <option value="active">Active</option>
            <option value="">All</option>
            <option value="open">Open</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="investigating">Investigating</option>
            <option value="resolved">Resolved</option>
          </Select>
          <Select value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="Severity">
            <option value="">All severities</option>
            {["critical", "high", "medium", "low", "info"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </Select>
          <Select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort">
            <option value="-detected_at">Newest</option>
            <option value="detected_at">Oldest</option>
            <option value="-anomaly_score">Highest score</option>
            <option value="-last_seen_at">Recently active</option>
          </Select>
        </div>
        {data.error ? (
          <div className="p-3">
            <ErrorState error={data.error} />
          </div>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Severity</Th>
                <Th>Status</Th>
                <Th>Title</Th>
                <Th>Server</Th>
                <Th>Detected</Th>
                <Th>Score</Th>
                <Th>Events</Th>
                <Th>Assignee</Th>
              </tr>
            </thead>
            <tbody>
              {data.isLoading && (
                <tr>
                  <Td colSpan={8}>
                    <Skeleton className="h-5" />
                  </Td>
                </tr>
              )}
              {data.data?.items.map((i) => (
                <tr key={i.id} className="hover:bg-accent/50">
                  <Td>
                    <SeverityBadge severity={i.severity} />
                  </Td>
                  <Td>
                    <Badge tone={STATUS_TONE[i.status]} className="capitalize">
                      {i.status}
                    </Badge>
                  </Td>
                  <Td className="max-w-md">
                    <Link href={`/incidents/${i.id}`} className="font-medium hover:underline">
                      {i.title}
                    </Link>{" "}
                    {i.is_simulated && <SimBadge />}
                  </Td>
                  <Td className="text-muted-foreground">{i.hostname ?? "—"}</Td>
                  <Td className="text-muted-foreground" title={fmtTime(i.detected_at, true)}>
                    {timeAgo(i.detected_at)}
                  </Td>
                  <Td className="font-mono text-xs">{i.anomaly_score?.toFixed(3) ?? "—"}</Td>
                  <Td className="tabular">{i.occurrence_count}</Td>
                  <Td className="text-muted-foreground">{i.assigned_user_id ? "assigned" : "—"}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        {data.data?.items.length === 0 && (
          <EmptyState icon={<Siren />} title="No incidents match">
            Incidents appear when the anomaly detector confirms abnormal behaviour or an alert rule fires.
          </EmptyState>
        )}
        {data.data && data.data.total > 25 && (
          <div className="flex justify-end gap-2 p-3">
            <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(page - 1)}>
              Prev
            </Button>
            <Button size="sm" variant="outline" disabled={page * 25 >= data.data.total} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}
