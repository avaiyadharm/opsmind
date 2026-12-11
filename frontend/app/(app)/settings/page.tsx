"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, ShieldCheck, UserPlus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Badge, Card, CardContent, CardHeader, CardTitle, Input, Label, PageHeader, Select, Table, Td, Th } from "@/components/ui/primitives";
import { fmtTime, timeAgo } from "@/lib/utils";
import { api } from "@/services/api";
import { can, useAuth } from "@/stores/auth";

type Settings = Record<string, Record<string, unknown>> & { note: string };
interface UserRow {
  id: string;
  name: string;
  email: string;
  role: string;
  is_active: boolean;
  created_at: string;
}
interface AgentRow {
  id: string;
  hostname: string;
  version: string | null;
  status: string;
  last_heartbeat: string | null;
  heartbeat_info: Record<string, unknown>;
}

function KV({ obj }: { obj: Record<string, unknown> }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
      {Object.entries(obj).map(([k, v]) => (
        <>
          <dt key={`${k}-k`} className="text-muted-foreground">
            {k.replaceAll("_", " ")}
          </dt>
          <dd key={`${k}-v`} className="font-mono text-xs">
            {v === null ? "—" : String(v)}
          </dd>
        </>
      ))}
    </dl>
  );
}

export default function SettingsPage() {
  const qc = useQueryClient();
  const role = useAuth((s) => s.me?.role);
  const admin = can(role, "admin");
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings") });
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<UserRow[]>("/users") });
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api<AgentRow[]>("/agents") });
  const audit = useQuery({
    queryKey: ["audit"],
    enabled: admin,
    queryFn: () => api<{ id: string; action: string; resource_type: string; timestamp: string; user_id: string | null }[]>("/audit-logs?page_size=30"),
  });
  const queue = useQuery({
    queryKey: ["queue"],
    enabled: admin,
    queryFn: () => api<{ stats: Record<string, number>; dead_letters: { kind: string; key: string; error: string; replay_id?: string }[] }>("/system/queue"),
    refetchInterval: 5000,
  });
  const replayJob = useMutation({
    mutationFn: (id: string) => api(`/system/queue/ai/${id}/replay`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Job queued for replay");
      void qc.invalidateQueries({ queryKey: ["queue"] });
      void qc.invalidateQueries({ queryKey: ["audit"] });
    },
    onError: (error) => toast.error(String(error)),
  });
  const [enrollKey, setEnrollKey] = useState<string | null>(null);
  const [invite, setInvite] = useState<{ name: string; email: string; password: string; role: string } | null>(null);
  const rotate = useMutation({
    mutationFn: () => api<{ enrollment_key: string }>("/agents/enrollment-key", { method: "POST" }),
    onSuccess: (r) => setEnrollKey(r.enrollment_key),
  });
  const addUser = useMutation({
    mutationFn: (b: NonNullable<typeof invite>) => api("/users", { method: "POST", json: b }),
    onSuccess: () => {
      toast.success("User added");
      setInvite(null);
      qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (e) => toast.error(String(e)),
  });
  const setRole = useMutation({
    mutationFn: (b: { id: string; role: string }) => api(`/users/${b.id}/role`, { method: "PUT", json: { role: b.role } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
    onError: (e) => toast.error(String(e)),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/agents/${id}/revoke`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["agents"] }),
  });
  const s = settings.data;

  return (
    <div>
      <PageHeader title="Settings" description="Organization, users, agents and runtime configuration. Secrets are never sent to the browser." />
      <Tabs defaultValue="general">
        <TabsList>
          <TabsTrigger value="general">General</TabsTrigger>
          <TabsTrigger value="users">Users & roles</TabsTrigger>
          <TabsTrigger value="agents">Agents & tokens</TabsTrigger>
          {admin && <TabsTrigger value="system">System</TabsTrigger>}
        </TabsList>
        <TabsContent value="general" className="mt-4 grid gap-4 lg:grid-cols-2">
          {s &&
            Object.entries(s)
              .filter(([k]) => k !== "note")
              .map(([k, v]) => (
                <Card key={k}>
                  <CardHeader>
                    <CardTitle className="capitalize">{k.replaceAll("_", " ")}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <KV obj={v as Record<string, unknown>} />
                  </CardContent>
                </Card>
              ))}
          {s && (
            <p className="text-xs text-muted-foreground lg:col-span-2">
              {s.note} Monitoring intervals, retention, thresholds and model/LLM providers are environment-configured to keep production changes reviewable.
            </p>
          )}
        </TabsContent>
        <TabsContent value="users" className="mt-4">
          <Card>
            <CardHeader>
              <CardTitle>Members</CardTitle>
              {admin && (
                <Button size="sm" onClick={() => setInvite({ name: "", email: "", password: "", role: "viewer" })}>
                  <UserPlus /> Add user
                </Button>
              )}
            </CardHeader>
            <Table>
              <thead>
                <tr>
                  <Th>Name</Th>
                  <Th>Email</Th>
                  <Th>Role</Th>
                  <Th>Joined</Th>
                </tr>
              </thead>
              <tbody>
                {users.data?.map((u) => (
                  <tr key={u.id}>
                    <Td className="font-medium">{u.name}</Td>
                    <Td className="text-muted-foreground">{u.email}</Td>
                    <Td>
                      {admin ? (
                        <Select value={u.role} onChange={(e) => setRole.mutate({ id: u.id, role: e.target.value })} aria-label={`Role for ${u.email}`}>
                          <option value="admin">admin</option>
                          <option value="operator">operator</option>
                          <option value="viewer">viewer</option>
                        </Select>
                      ) : (
                        <Badge tone="blue">{u.role}</Badge>
                      )}
                    </Td>
                    <Td className="text-muted-foreground">{fmtTime(u.created_at, true)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <CardContent className="text-xs text-muted-foreground">
              <ShieldCheck className="mr-1 inline size-3.5" /> <b>Admin</b>: users, agents, rules, models · <b>Operator</b>: investigate, acknowledge, resolve,
              upload knowledge · <b>Viewer</b>: read-only.
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="agents" className="mt-4 space-y-4">
          {admin && (
            <Card>
              <CardHeader>
                <CardTitle>Agent enrollment key</CardTitle>
                <Button size="sm" variant="outline" onClick={() => rotate.mutate()}>
                  <KeyRound /> Generate new key
                </Button>
              </CardHeader>
              <CardContent className="text-sm text-muted-foreground">
                Agents use the enrollment key once to register; each then receives its own revocable token (stored hashed). Generating a new key invalidates the
                previous one for new registrations.
                <pre className="mt-3 overflow-x-auto rounded-md bg-muted p-3 font-mono text-xs text-foreground">{`export OPSMIND_AGENT_BACKEND_URL=https://opsmind.example.com\nexport OPSMIND_AGENT_ENROLLMENT_KEY=<key>\npython -m agent.main`}</pre>
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader>
              <CardTitle>Registered agents</CardTitle>
            </CardHeader>
            <Table>
              <thead>
                <tr>
                  <Th>Host</Th>
                  <Th>Version</Th>
                  <Th>Status</Th>
                  <Th>Last heartbeat</Th>
                  <Th>Buffered</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {agents.data?.map((a) => (
                  <tr key={a.id}>
                    <Td className="font-medium">{a.hostname}</Td>
                    <Td className="font-mono text-xs">{a.version}</Td>
                    <Td>
                      <Badge tone={a.status === "active" ? "success" : "neutral"}>{a.status}</Badge>
                    </Td>
                    <Td className="text-muted-foreground">{timeAgo(a.last_heartbeat)}</Td>
                    <Td className="tabular">{String(a.heartbeat_info?.buffered ?? "—")}</Td>
                    <Td>
                      {admin && a.status === "active" && (
                        <Button size="sm" variant="ghost" className="text-danger" onClick={() => revoke.mutate(a.id)}>
                          Revoke
                        </Button>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>
        </TabsContent>
        {admin && (
          <TabsContent value="system" className="mt-4 grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Organization job queue</CardTitle>
              </CardHeader>
              <CardContent>
                {queue.isError && <p className="text-sm text-danger">Queue status is unavailable.</p>}
                {queue.data && <KV obj={queue.data.stats} />}
                {queue.data?.dead_letters.length ? (
                  <div className="mt-3 space-y-1 text-xs">
                    {queue.data.dead_letters.map((d, i) => (
                      <div key={i} className="rounded border border-danger/30 p-2">
                        <b>{d.kind}</b> {d.key}
                        <div className="text-danger">{d.error}</div>
                        {d.replay_id && (
                          <Button
                            className="mt-2"
                            size="sm"
                            variant="outline"
                            disabled={replayJob.isPending}
                            onClick={() => d.replay_id && replayJob.mutate(d.replay_id)}
                          >
                            Retry job
                          </Button>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  queue.data && <p className="mt-3 text-xs text-muted-foreground">No failed jobs.</p>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Audit log</CardTitle>
              </CardHeader>
              <CardContent className="max-h-80 space-y-1 overflow-y-auto text-xs scrollbar-thin">
                {audit.data?.map((a) => (
                  <div key={a.id} className="flex gap-2">
                    <span className="text-muted-foreground">{fmtTime(a.timestamp, true)}</span>
                    <span className="font-mono">{a.action}</span>
                    <span className="text-muted-foreground">{a.resource_type}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          </TabsContent>
        )}
      </Tabs>
      <Dialog
        open={!!enrollKey}
        onOpenChange={(o) => !o && setEnrollKey(null)}
        title="New enrollment key"
        description="Shown once. Store it in your secret manager."
      >
        <div className="flex gap-2">
          <Input readOnly value={enrollKey ?? ""} className="font-mono text-xs" />
          <Button
            variant="outline"
            size="icon"
            aria-label="Copy"
            onClick={() => {
              navigator.clipboard.writeText(enrollKey ?? "");
              toast.success("Copied");
            }}
          >
            <Copy />
          </Button>
        </div>
      </Dialog>
      <Dialog open={!!invite} onOpenChange={(o) => !o && setInvite(null)} title="Add user">
        {invite && (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              addUser.mutate(invite);
            }}
          >
            {(["name", "email", "password"] as const).map((k) => (
              <div key={k} className="space-y-1">
                <Label className="capitalize">{k === "password" ? "Initial password (min 10, letters + digits)" : k}</Label>
                <Input
                  type={k === "password" ? "password" : k === "email" ? "email" : "text"}
                  required
                  value={invite[k]}
                  onChange={(e) => setInvite({ ...invite, [k]: e.target.value })}
                />
              </div>
            ))}
            <div className="space-y-1">
              <Label>Role</Label>
              <Select value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })}>
                <option value="viewer">viewer</option>
                <option value="operator">operator</option>
                <option value="admin">admin</option>
              </Select>
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setInvite(null)}>
                Cancel
              </Button>
              <Button type="submit">Add</Button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}
