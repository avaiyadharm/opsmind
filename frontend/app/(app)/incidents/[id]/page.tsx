"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Bot, CheckCircle2, FileText, Info, RefreshCw, Search, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { MetricChart, SERIES_COLORS } from "@/components/charts/metric-chart";
import { Button } from "@/components/ui/button";
import { Dialog, Tooltip } from "@/components/ui/overlays";
import {
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  Label,
  SeverityBadge,
  SimBadge,
  Skeleton,
  STATUS_TONE,
  Table,
  Td,
  Textarea,
  Th,
} from "@/components/ui/primitives";
import { cn, fmtTime, timeAgo } from "@/lib/utils";
import { api, qs } from "@/services/api";
import { can, useAuth } from "@/stores/auth";
import type { Diagnosis, EvidenceRef, IncidentDetail, MetricPoint, TimelineEvent } from "@/types/api";

const CONF_TONE = { low: "neutral", medium: "warning", high: "blue" } as const;

function EvidenceChip({ id, evidence }: { id: string; evidence: EvidenceRef[] }) {
  const e = evidence.find((x) => x.id === id);
  return (
    <Tooltip
      content={
        e ? (
          <div>
            <div className="font-medium">{e.title}</div>
            <div className="mt-1 line-clamp-6 text-muted-foreground">{e.content}</div>
          </div>
        ) : (
          "evidence not found"
        )
      }
    >
      <span
        className={cn(
          "cursor-help rounded border px-1 font-mono text-[10px]",
          e?.kind === "document" ? "border-violet/40 text-violet" : "border-primary/40 text-primary",
        )}
      >
        {id}
      </span>
    </Tooltip>
  );
}

function DiagnosisPanel({ d }: { d: Diagnosis }) {
  const r = d.report;
  const docs = d.evidence.filter((e) => e.kind === "document");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Bot className="size-4 text-violet" /> {d.model_name} · {fmtTime(d.created_at, true)}
        {r.requires_human_review && (
          <Badge tone="warning">
            <ShieldAlert className="size-3" /> requires human review
          </Badge>
        )}
      </div>
      <p className="text-sm">{r.incident_summary}</p>
      {r.observed_symptoms.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Observed facts</h4>
          <ul className="list-disc space-y-0.5 pl-5 text-sm">
            {r.observed_symptoms.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h4 className="mb-1 flex items-center gap-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
          Potential root causes (hypotheses)
          <Tooltip content="Confidence is a qualitative label from the diagnosis engine, not a calibrated probability. 'Verified' means every cited evidence id exists and named entities appear in the evidence — not that the cause is confirmed.">
            <Info className="size-3" />
          </Tooltip>
        </h4>
        {r.potential_root_causes.length === 0 && (
          <p className="text-sm text-muted-foreground">No supported hypothesis could be formed from the available evidence.</p>
        )}
        <div className="space-y-2">
          {r.potential_root_causes.map((c, i) => (
            <div key={i} className="rounded-md border p-3">
              <div className="flex flex-wrap items-start gap-2">
                <p className="flex-1 text-sm font-medium">{c.cause}</p>
                <Badge tone={CONF_TONE[c.confidence]}>confidence: {c.confidence}</Badge>
                {c.verified ? (
                  <Badge tone="success">
                    <CheckCircle2 className="size-3" /> evidence-checked
                  </Badge>
                ) : (
                  <Badge tone="warning">
                    <AlertTriangle className="size-3" /> unsupported
                  </Badge>
                )}
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
                supporting: {c.supporting_evidence.length ? c.supporting_evidence.map((e) => <EvidenceChip key={e} id={e} evidence={d.evidence} />) : "none"}
                {c.contradictory_evidence.length > 0 && (
                  <>
                    {" "}
                    · contradicting:{" "}
                    {c.contradictory_evidence.map((e) => (
                      <EvidenceChip key={e} id={e} evidence={d.evidence} />
                    ))}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
      {r.recommended_investigation_steps.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Recommended investigation steps</h4>
          <ol className="list-decimal space-y-0.5 pl-5 text-sm">
            {r.recommended_investigation_steps.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ol>
        </div>
      )}
      {r.recommended_actions.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Recommended actions (advisory — never executed automatically)
          </h4>
          <ul className="list-disc space-y-0.5 pl-5 text-sm">
            {r.recommended_actions.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      )}
      {(r.missing_information.length > 0 || r.uncertainty) && (
        <div className="rounded-md border border-warning/30 bg-warning/5 p-3 text-sm">
          <p className="font-medium text-warning">Limitations & uncertainty</p>
          {r.missing_information.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-muted-foreground">
              {r.missing_information.map((m, i) => (
                <li key={i}>{m}</li>
              ))}
            </ul>
          )}
          {r.uncertainty && <p className="mt-1 text-muted-foreground">{r.uncertainty}</p>}
        </div>
      )}
      {docs.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Retrieved documentation</h4>
          <div className="space-y-1.5">
            {docs.map((e) => (
              <details key={e.id} className="rounded-md border p-2 text-sm">
                <summary className="cursor-pointer">
                  <span className="mr-1 font-mono text-xs text-violet">[{e.id}]</span>
                  {e.title}
                </summary>
                <p className="mt-2 whitespace-pre-wrap text-xs text-muted-foreground">{e.content}</p>
              </details>
            ))}
          </div>
        </div>
      )}
      <details className="text-xs text-muted-foreground">
        <summary className="cursor-pointer">Diagnostic workflow trace ({d.trace.length} steps)</summary>
        <Table className="mt-2">
          <thead>
            <tr>
              <Th>Node</Th>
              <Th>Iter</Th>
              <Th>Status</Th>
              <Th>ms</Th>
              <Th>Note</Th>
            </tr>
          </thead>
          <tbody>
            {d.trace.map((t, i) => (
              <tr key={i}>
                <Td className="font-mono">{t.node}</Td>
                <Td>{t.iteration}</Td>
                <Td>
                  <Badge tone={t.status === "ok" ? "success" : "warning"}>{t.status}</Badge>
                </Td>
                <Td className="tabular">{t.duration_ms}</Td>
                <Td className="max-w-xs truncate">{t.note}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </details>
    </div>
  );
}

export default function IncidentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const role = useAuth((s) => s.me?.role);
  const [resolveOpen, setResolveOpen] = useState(false);
  const [notes, setNotes] = useState("");
  const [addKb, setAddKb] = useState(true);
  const inc = useQuery({ queryKey: ["incident", id], queryFn: () => api<IncidentDetail>(`/incidents/${id}`), refetchInterval: 15_000 });
  const timeline = useQuery({ queryKey: ["incident", id, "timeline"], queryFn: () => api<TimelineEvent[]>(`/incidents/${id}/timeline`) });
  const i = inc.data;
  const window = i
    ? {
        start: new Date(new Date(i.detected_at).getTime() - 20 * 60_000).toISOString(),
        end: new Date(Math.min(Date.now(), new Date(i.last_seen_at).getTime() + 15 * 60_000)).toISOString(),
      }
    : null;
  const chart = useQuery({
    queryKey: ["incident", id, "chart", window?.start],
    enabled: !!i?.server_id && !!window,
    queryFn: () => api<{ points: MetricPoint[] }>(`/metrics/history${qs({ server_id: i!.server_id, start: window!.start, end: window!.end })}`),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["incident", id] });
  const act = useMutation({
    mutationFn: (a: { path: string; body?: unknown }) => api(`/incidents/${id}/${a.path}`, { method: "POST", json: a.body ?? {} }),
    onSuccess: () => {
      refresh();
      qc.invalidateQueries({ queryKey: ["incidents"] });
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Action failed"),
  });
  const diagnose = useMutation({
    mutationFn: () => api(`/incidents/${id}/diagnose`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Diagnosis updated");
      refresh();
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Diagnosis failed"),
  });
  if (inc.error) return <ErrorState error={inc.error} />;
  if (!i) return <Skeleton className="h-96" />;
  const operator = can(role, "operator");
  const evidence = Object.fromEntries(i.evidence.map((e) => [e.evidence_type, e.details]));
  const procs =
    (evidence.process?.processes as { pid: number; name: string; cpu_percent: number; memory_percent: number; num_threads: number }[] | undefined) ?? [];
  const sigs = (evidence.log?.signatures as { signature: string; severity: string; count: number; sample: string }[] | undefined) ?? [];
  const deps = evidence.dependency as { impacted?: string[]; upstream?: string[] } | undefined;

  return (
    <div>
      <Link href="/incidents" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-3" /> Incidents
      </Link>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={i.severity} />
            <Badge tone={STATUS_TONE[i.status]} className="capitalize" data-testid="incident-status">
              {i.status}
            </Badge>
            {i.is_simulated && <SimBadge />}
          </div>
          <h1 className="mt-2 text-lg font-semibold tracking-tight">{i.title}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {i.hostname && (
              <Link className="hover:underline" href={`/servers/${i.server_id}`}>
                {i.hostname}
              </Link>
            )}{" "}
            · detected {fmtTime(i.detected_at, true)} ({timeAgo(i.detected_at)}) · {i.occurrence_count} anomalous events · score{" "}
            {i.anomaly_score?.toFixed(3) ?? "—"}
          </p>
        </div>
        {operator && (
          <div className="flex flex-wrap gap-2">
            {i.status === "open" && (
              <Button size="sm" variant="outline" onClick={() => act.mutate({ path: "acknowledge" })}>
                Acknowledge
              </Button>
            )}
            {(i.status === "open" || i.status === "acknowledged") && (
              <Button size="sm" variant="outline" onClick={() => act.mutate({ path: "status", body: { status: "investigating" } })}>
                <Search /> Investigate
              </Button>
            )}
            {i.status !== "resolved" ? (
              <Button size="sm" onClick={() => setResolveOpen(true)}>
                Resolve
              </Button>
            ) : (
              <Button size="sm" variant="outline" onClick={() => act.mutate({ path: "status", body: { status: "open" } })}>
                Reopen
              </Button>
            )}
            <Button size="sm" variant="secondary" onClick={() => diagnose.mutate()} disabled={diagnose.isPending}>
              <RefreshCw className={cn(diagnose.isPending && "animate-spin")} /> {diagnose.isPending ? "Diagnosing…" : "Re-run diagnosis"}
            </Button>
          </div>
        )}
      </div>

      <div className="grid gap-4 xl:grid-cols-5">
        <div className="space-y-4 xl:col-span-3">
          <Card>
            <CardHeader>
              <CardTitle>AI diagnosis</CardTitle>
            </CardHeader>
            <CardContent>
              {i.diagnoses[0] ? (
                <DiagnosisPanel d={i.diagnoses[0]} />
              ) : (
                <EmptyState icon={<Bot />} title="Diagnosis pending">
                  The AI worker diagnoses new incidents automatically. Monitoring continues to work if the AI provider is unavailable.
                </EmptyState>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Metrics around detection</CardTitle>
              <span className="text-xs text-muted-foreground">red dots = samples flagged anomalous</span>
            </CardHeader>
            <CardContent>
              {chart.isLoading ? (
                <Skeleton className="h-[220px]" />
              ) : (
                <MetricChart
                  data={chart.data?.points ?? []}
                  anomalies
                  withDate
                  series={[
                    { key: "cpu", label: "CPU", color: SERIES_COLORS.cpu },
                    { key: "memory", label: "Memory", color: SERIES_COLORS.memory },
                    { key: "disk", label: "Disk", color: SERIES_COLORS.disk },
                  ]}
                />
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Correlated logs</CardTitle>
              <span className="text-xs text-muted-foreground">warning+ signatures, −10 min … +2 min</span>
            </CardHeader>
            <CardContent className="space-y-1.5">
              {sigs.length === 0 && <EmptyState title="No correlated warning/error logs" />}
              {sigs.map((s) => (
                <div key={s.signature} className="flex items-start gap-2 font-mono text-xs">
                  <Badge tone={s.severity === "WARNING" ? "warning" : "danger"}>{s.severity}</Badge>
                  <Badge tone="neutral">×{s.count}</Badge>
                  <Link href={`/logs?q=`} className="break-all hover:underline">
                    {s.sample}
                  </Link>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>Affected metrics</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              {i.affected_metrics.map((m) => (
                <Badge key={m.metric} tone="blue" className="text-xs">
                  {m.metric}
                  {m.deviation != null && ` · dev ${m.deviation}`}
                  {m.rule && ` · rule "${m.rule}"`}
                </Badge>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Timeline</CardTitle>
            </CardHeader>
            <CardContent>
              <ol className="relative ml-2 border-l">
                {timeline.data?.map((t) => (
                  <li key={t.id} className="mb-3 ml-4">
                    <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full border-2 border-background bg-primary" />
                    <p className="text-sm">{t.message}</p>
                    <p className="text-xs text-muted-foreground">
                      {fmtTime(t.timestamp, true)} · {t.kind}
                    </p>
                  </li>
                ))}
              </ol>
              {i.resolution_notes && (
                <div className="mt-2 rounded-md border border-success/30 bg-success/5 p-2 text-sm">
                  <span className="font-medium text-success">Resolution:</span> {i.resolution_notes}
                </div>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Process evidence</CardTitle>
            </CardHeader>
            {procs.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>PID</Th>
                    <Th>Name</Th>
                    <Th>CPU</Th>
                    <Th>Mem</Th>
                  </tr>
                </thead>
                <tbody>
                  {procs.map((p) => (
                    <tr key={p.pid}>
                      <Td className="font-mono text-xs">{p.pid}</Td>
                      <Td>{p.name}</Td>
                      <Td className="tabular">{p.cpu_percent?.toFixed(1)}%</Td>
                      <Td className="tabular">{p.memory_percent?.toFixed(1)}%</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <EmptyState title="No process snapshot captured" />
            )}
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Service impact</CardTitle>
              <Link href="/service-map" className="text-xs text-primary hover:underline">
                Service map
              </Link>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {!deps && <p className="text-muted-foreground">No declared dependencies for this server.</p>}
              {deps?.impacted && (
                <div>
                  <span className="text-xs text-muted-foreground">Potentially impacted (BFS over dependants): </span>
                  {deps.impacted.map((s) => (
                    <Badge key={s} tone="danger" className="mr-1">
                      {s}
                    </Badge>
                  ))}
                </div>
              )}
              {deps?.upstream && deps.upstream.length > 0 && (
                <div>
                  <span className="text-xs text-muted-foreground">Upstream dependencies: </span>
                  {deps.upstream.map((s) => (
                    <Badge key={s} className="mr-1">
                      {s}
                    </Badge>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Related incidents</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1 pt-2">
              {i.related.length === 0 && <p className="text-sm text-muted-foreground">No similar incidents in the last 30 days.</p>}
              {i.related.map((r) => (
                <Link key={r.id} href={`/incidents/${r.id}`} className="flex items-center gap-2 rounded-md p-1.5 text-sm hover:bg-accent">
                  <FileText className="size-3.5 text-muted-foreground" />
                  <span className="flex-1 truncate">{r.title}</span>
                  <Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge>
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>

      <Dialog
        open={resolveOpen}
        onOpenChange={setResolveOpen}
        title="Resolve incident"
        description="Describe the confirmed root cause and the fix. Resolved incidents can be indexed into the knowledge base for future diagnoses."
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <Label htmlFor="notes">Resolution notes</Label>
            <Textarea
              id="notes"
              rows={5}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Confirmed root cause, mitigation, follow-ups…"
            />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={addKb} onChange={(e) => setAddKb(e.target.checked)} /> Add to knowledge base
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setResolveOpen(false)}>
              Cancel
            </Button>
            <Button
              disabled={notes.trim().length < 3 || act.isPending}
              onClick={() =>
                act.mutate(
                  { path: "resolve", body: { resolution_notes: notes, add_to_knowledge_base: addKb } },
                  {
                    onSuccess: () => {
                      setResolveOpen(false);
                      toast.success("Incident resolved");
                    },
                  },
                )
              }
            >
              Resolve incident
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
