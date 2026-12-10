"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Card, EmptyState, Input, Label, PageHeader, Select, SeverityBadge, Skeleton, Table, Td, Th } from "@/components/ui/primitives";
import { api } from "@/services/api";
import { can, useAuth } from "@/stores/auth";
import type { AlertRule } from "@/types/api";

const METRICS = ["cpu_usage", "memory_usage", "disk_usage", "load_average", "network_sent", "network_received", "process_count"];
const EMPTY = { name: "", metric: "cpu_usage", condition: ">=", threshold: 90, duration_seconds: 60, severity: "medium", enabled: true };

export default function AlertsPage() {
  const qc = useQueryClient();
  const admin = can(
    useAuth((s) => s.me?.role),
    "admin",
  );
  const rules = useQuery({ queryKey: ["rules"], queryFn: () => api<AlertRule[]>("/alert-rules") });
  const [editing, setEditing] = useState<(typeof EMPTY & { id?: string }) | null>(null);
  const save = useMutation({
    mutationFn: (r: typeof EMPTY & { id?: string }) => {
      const { id, ...body } = r;
      return api(id ? `/alert-rules/${id}` : "/alert-rules", { method: id ? "PUT" : "POST", json: body });
    },
    onSuccess: () => {
      toast.success("Rule saved");
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["rules"] });
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Save failed"),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/alert-rules/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rules"] }),
  });

  return (
    <div>
      <PageHeader
        title="Alert rules"
        description="Deterministic threshold rules evaluated alongside the ML detector. Breaches create (or join) incidents with the rule's severity as a floor."
        actions={
          admin && (
            <Button onClick={() => setEditing({ ...EMPTY })}>
              <Plus /> New rule
            </Button>
          )
        }
      />
      <Card>
        <Table>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Condition</Th>
              <Th>Sustained for</Th>
              <Th>Severity</Th>
              <Th>Enabled</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rules.isLoading && (
              <tr>
                <Td colSpan={6}>
                  <Skeleton className="h-5" />
                </Td>
              </tr>
            )}
            {rules.data?.map((r) => (
              <tr key={r.id}>
                <Td className="font-medium">{r.name}</Td>
                <Td className="font-mono text-xs">
                  {r.metric} {r.condition} {r.threshold}
                </Td>
                <Td>{r.duration_seconds ? `${r.duration_seconds}s` : "immediately"}</Td>
                <Td>
                  <SeverityBadge severity={r.severity} />
                </Td>
                <Td>{r.enabled ? <Badge tone="success">on</Badge> : <Badge>off</Badge>}</Td>
                <Td>
                  {admin && (
                    <div className="flex justify-end gap-1">
                      <Button size="icon" variant="ghost" aria-label="Edit" onClick={() => setEditing({ ...r })}>
                        <Pencil />
                      </Button>
                      <Button size="icon" variant="ghost" aria-label="Delete" onClick={() => del.mutate(r.id)}>
                        <Trash2 />
                      </Button>
                    </div>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        {rules.data?.length === 0 && <EmptyState icon={<BellRing />} title="No alert rules" />}
      </Card>
      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)} title={editing?.id ? "Edit rule" : "New alert rule"}>
        {editing && (
          <form
            className="grid gap-3 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(editing);
            }}
          >
            <div className="space-y-1 sm:col-span-2">
              <Label>Name</Label>
              <Input required value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>Metric</Label>
              <Select className="w-full" value={editing.metric} onChange={(e) => setEditing({ ...editing, metric: e.target.value })}>
                {METRICS.map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </Select>
            </div>
            <div className="flex gap-2">
              <div className="space-y-1">
                <Label>Condition</Label>
                <Select value={editing.condition} onChange={(e) => setEditing({ ...editing, condition: e.target.value })}>
                  {[">", ">=", "<", "<="].map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </Select>
              </div>
              <div className="flex-1 space-y-1">
                <Label>Threshold</Label>
                <Input type="number" step="any" value={editing.threshold} onChange={(e) => setEditing({ ...editing, threshold: Number(e.target.value) })} />
              </div>
            </div>
            <div className="space-y-1">
              <Label>Sustained for (seconds)</Label>
              <Input
                type="number"
                min={0}
                value={editing.duration_seconds}
                onChange={(e) => setEditing({ ...editing, duration_seconds: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label>Severity</Label>
              <Select className="w-full" value={editing.severity} onChange={(e) => setEditing({ ...editing, severity: e.target.value })}>
                {["info", "low", "medium", "high", "critical"].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </Select>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={editing.enabled} onChange={(e) => setEditing({ ...editing, enabled: e.target.checked })} /> Enabled
            </label>
            <div className="flex justify-end gap-2 sm:col-span-2">
              <Button type="button" variant="ghost" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={save.isPending}>
                Save
              </Button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}
