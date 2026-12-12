"use client";

import "@xyflow/react/dist/style.css";

import { useQuery } from "@tanstack/react-query";
import { Background, Controls, type Edge, MarkerType, type Node, ReactFlow } from "@xyflow/react";
import { Database, Globe, Layers, Network, Server, Zap } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, ErrorState, PageHeader, SeverityBadge, Skeleton } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";
import { api } from "@/services/api";
import type { ServiceNodeT } from "@/types/api";

interface Graph {
  nodes: ServiceNodeT[];
  edges: { source: string; target: string }[];
  cycle: string[] | null;
  startup_order: string[];
}
const ICON: Record<string, typeof Server> = {
  database: Database,
  cache: Zap,
  external: Globe,
  load_balancer: Layers,
  service: Server,
  queue: Layers,
  server: Server,
};

/** Layered layout: depth = longest path from a root (a node nobody depends on). */
function layout(g: Graph) {
  const deps = new Map(g.nodes.map((n) => [n.id, [] as string[]]));
  const indeg = new Map(g.nodes.map((n) => [n.id, 0]));
  g.edges.forEach((e) => {
    deps.get(e.source)?.push(e.target);
    indeg.set(e.target, (indeg.get(e.target) ?? 0) + 1);
  });
  const depth = new Map<string, number>();
  const visit = (id: string, d: number, seen: Set<string>) => {
    if (seen.has(id)) return; // cycle-safe
    depth.set(id, Math.max(depth.get(id) ?? 0, d));
    seen.add(id);
    deps.get(id)?.forEach((t) => visit(t, d + 1, new Set(seen)));
  };
  g.nodes.filter((n) => !indeg.get(n.id)).forEach((n) => visit(n.id, 0, new Set()));
  g.nodes.forEach((n) => !depth.has(n.id) && depth.set(n.id, 0));
  const rows = new Map<number, string[]>();
  depth.forEach((d, id) => rows.set(d, [...(rows.get(d) ?? []), id]));
  const pos = new Map<string, { x: number; y: number }>();
  rows.forEach((ids, d) => ids.forEach((id, i) => pos.set(id, { x: (i - (ids.length - 1) / 2) * 230, y: d * 130 })));
  return pos;
}

export default function ServiceMapPage() {
  const graph = useQuery({ queryKey: ["service-graph"], queryFn: () => api<Graph>("/services/dependencies"), refetchInterval: 15_000 });
  const [selected, setSelected] = useState<string | null>(null);
  const { nodes, edges } = useMemo(() => {
    if (!graph.data) return { nodes: [] as Node[], edges: [] as Edge[] };
    const pos = layout(graph.data);
    const nodes: Node[] = graph.data.nodes.map((n) => {
      const Icon = ICON[n.kind] ?? Server;
      return {
        id: n.id,
        position: pos.get(n.id) ?? { x: 0, y: 0 },
        data: {
          label: (
            <div className="flex items-center gap-2 text-left">
              <Icon className="size-4 shrink-0" />
              <div className="min-w-0">
                <div className="truncate text-xs font-semibold">{n.name}</div>
                <div className="truncate text-[10px] opacity-70">{n.hostname ?? n.kind}</div>
              </div>
            </div>
          ),
        },
        style: {
          width: 180,
          borderRadius: 8,
          padding: 8,
          fontSize: 12,
          background: "hsl(var(--panel))",
          color: "hsl(var(--foreground))",
          border: `1.5px solid ${n.directly_affected ? "hsl(var(--danger))" : n.impacted ? "hsl(var(--warning))" : n.id === selected ? "hsl(var(--primary))" : "hsl(var(--border))"}`,
          boxShadow: n.directly_affected ? "0 0 0 4px hsl(var(--danger) / 0.15)" : undefined,
        },
      };
    });
    const affected = new Set(graph.data.nodes.filter((n) => n.directly_affected || n.impacted).map((n) => n.id));
    const edges: Edge[] = graph.data.edges.map((e) => ({
      id: `${e.source}-${e.target}`,
      source: e.source,
      target: e.target,
      animated: affected.has(e.target),
      markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: affected.has(e.target) ? "hsl(var(--danger))" : "hsl(var(--muted-foreground))", strokeWidth: 1.4 },
    }));
    return { nodes, edges };
  }, [graph.data, selected]);
  const sel = graph.data?.nodes.find((n) => n.id === selected);

  return (
    <div>
      <PageHeader title="Service map" description="Explore declared dependencies and the services affected by active incidents." />
      {graph.error && <ErrorState error={graph.error} />}
      {graph.data?.cycle && (
        <div className="mb-3 rounded-md border border-warning/30 bg-warning/5 p-2 text-sm text-warning">
          Dependency cycle detected: {graph.data.cycle.join(" → ")}
        </div>
      )}
      <ul aria-label="Map legend" className="mb-3 flex flex-wrap items-center gap-2">
        <li>
          <Badge tone="danger">Direct impact</Badge>
        </li>
        <li>
          <Badge tone="warning">Dependent service</Badge>
        </li>
        <li className="text-xs text-muted-foreground">Arrows point to dependencies</li>
      </ul>
      <div className="grid gap-4 xl:grid-cols-4">
        <Card className="h-[min(560px,65dvh)] min-h-80 overflow-hidden xl:col-span-3">
          {graph.isLoading ? (
            <Skeleton className="h-full" />
          ) : nodes.length === 0 ? (
            <EmptyState icon={<Network />} title="No dependencies declared">
              OpsMind never invents dependencies. Declare services and edges via the API (POST /api/v1/services/nodes, /edges) or the seed script.
            </EmptyState>
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              fitView
              onNodeClick={(_, n) => setSelected(n.id)}
              proOptions={{ hideAttribution: true }}
              nodesConnectable={false}
            >
              <Background color="hsl(var(--border))" gap={20} />
              <Controls showInteractive={false} />
            </ReactFlow>
          )}
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{sel ? sel.name : "Inspect a node"}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {!sel && <p className="text-muted-foreground">Click a node to see its dependencies and incidents.</p>}
            {sel && (
              <>
                <div className="flex flex-wrap gap-1">
                  <Badge>{sel.kind}</Badge>
                  <Badge tone="blue">importance {sel.importance}</Badge>
                  {sel.hostname && (
                    <Link href={`/servers/${sel.server_id}`}>
                      <Badge tone="violet">{sel.hostname}</Badge>
                    </Link>
                  )}
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Depends on</p>
                  <p>{sel.depends_on.join(", ") || "—"}</p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Depended on by</p>
                  <p>{sel.dependants.join(", ") || "—"}</p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Active incidents</p>
                  {sel.incidents.length === 0 ? (
                    <p className={cn(sel.impacted && "text-warning")}>{sel.impacted ? "None directly — but an upstream dependency is affected" : "None"}</p>
                  ) : (
                    sel.incidents.map((i) => (
                      <Link key={i.id} href={`/incidents/${i.id}`} className="mt-1 flex items-center gap-2 hover:underline">
                        <SeverityBadge severity={i.severity} /> <span className="truncate">{i.title}</span>
                      </Link>
                    ))
                  )}
                </div>
              </>
            )}
            {graph.data && graph.data.startup_order.length > 0 && (
              <div className="border-t pt-3">
                <p className="text-xs text-muted-foreground">Safe startup order (topological sort)</p>
                <p className="text-xs">{graph.data.startup_order.join(" → ")}</p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
