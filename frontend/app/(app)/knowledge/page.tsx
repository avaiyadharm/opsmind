"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, PageHeader, Select, Skeleton, Table, Td, Th } from "@/components/ui/primitives";
import { fmtTime } from "@/lib/utils";
import { api, ApiError, qs } from "@/services/api";
import { can, useAuth } from "@/stores/auth";
import type { Chunk, KnowledgeDoc, Page, SearchHit } from "@/types/api";

const STATUS: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  indexed: "success",
  processing: "warning",
  pending: "warning",
  failed: "danger",
};

export default function KnowledgePage() {
  const qc = useQueryClient();
  const role = useAuth((s) => s.me?.role);
  const fileRef = useRef<HTMLInputElement>(null);
  const [docType, setDocType] = useState("runbook");
  const [filter, setFilter] = useState("");
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [viewing, setViewing] = useState<KnowledgeDoc | null>(null);
  const docs = useQuery({
    queryKey: ["docs", filter],
    queryFn: () => api<Page<KnowledgeDoc>>(`/knowledge/documents${qs({ q: filter, page_size: 100 })}`),
    refetchInterval: (q) => (q.state.data?.items.some((d) => d.processing_status === "pending" || d.processing_status === "processing") ? 2000 : false),
  });
  const chunks = useQuery({ queryKey: ["chunks", viewing?.id], enabled: !!viewing, queryFn: () => api<Chunk[]>(`/knowledge/documents/${viewing!.id}/chunks`) });
  const search = useMutation({
    mutationFn: () =>
      api<{ hits: SearchHit[]; timings_ms: Record<string, number>; embedding_model: string; reranker: string | null }>("/knowledge/search", {
        method: "POST",
        json: { query, mode, top_k: 6 },
      }),
  });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("document_type", docType);
      return api<KnowledgeDoc>("/knowledge/documents", { method: "POST", body: fd });
    },
    onSuccess: (d) => {
      toast.success(`Uploaded "${d.title}" — indexing`);
      qc.invalidateQueries({ queryKey: ["docs"] });
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Upload failed"),
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/knowledge/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Document deleted");
      qc.invalidateQueries({ queryKey: ["docs"] });
    },
  });
  const reindex = useMutation({
    mutationFn: (id: string) => api(`/knowledge/documents/${id}/reindex`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["docs"] }),
  });
  const operator = can(role, "operator");

  return (
    <div>
      <PageHeader
        title="Knowledge base"
        description="Runbooks, documentation and resolved incident reports used for retrieval-augmented diagnosis (Markdown, text, PDF, JSON · max 10 MB)."
        actions={
          operator && (
            <>
              <Select value={docType} onChange={(e) => setDocType(e.target.value)} aria-label="Document type">
                <option value="runbook">Runbook</option>
                <option value="documentation">Documentation</option>
                <option value="incident_report">Incident report</option>
                <option value="postmortem">Postmortem</option>
                <option value="other">Other</option>
              </Select>
              <input
                ref={fileRef}
                type="file"
                accept=".md,.markdown,.txt,.pdf,.json"
                className="hidden"
                data-testid="kb-file"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) upload.mutate(f);
                  e.target.value = "";
                }}
              />
              <Button onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
                <Upload /> {upload.isPending ? "Uploading…" : "Upload"}
              </Button>
            </>
          )
        }
      />
      <Card className="mb-4">
        <CardHeader>
          <CardTitle>Retrieval playground</CardTitle>
          <span className="text-xs text-muted-foreground">compare keyword (BM25), vector, hybrid (RRF) and reranked retrieval</span>
        </CardHeader>
        <CardContent>
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (query.trim().length > 1) search.mutate();
            }}
          >
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. FATAL: too many clients already"
              className="max-w-lg"
              aria-label="Search knowledge"
            />
            <Select value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Retrieval mode">
              <option value="hybrid">Hybrid (RRF)</option>
              <option value="sparse">Keyword (BM25)</option>
              <option value="dense">Vector</option>
              <option value="hybrid_rerank">Hybrid + rerank</option>
              <option value="adaptive">Rerank on disagreement</option>
            </Select>
            <Button type="submit" variant="secondary" disabled={search.isPending}>
              <Search /> Search
            </Button>
          </form>
          {search.data && (
            <div className="mt-3 space-y-2">
              <p className="text-xs text-muted-foreground">
                embedder {search.data.embedding_model} · reranker {search.data.reranker ?? "disabled"} · {search.data.timings_ms.total_ms?.toFixed(1)} ms
              </p>
              {search.data.hits.length === 0 && <p className="text-sm text-muted-foreground">No matching chunks.</p>}
              {search.data.hits.map((h, i) => (
                <div key={h.chunk_id} className="rounded-md border p-3">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="font-mono text-xs text-muted-foreground">#{i + 1}</span>
                    <span className="font-medium">{h.citation}</span>
                    {Object.entries(h.ranks).map(([k, v]) => (
                      <Badge key={k} tone={k === "dense" ? "violet" : "blue"}>
                        {k} rank {v}
                      </Badge>
                    ))}
                    <span className="ml-auto font-mono text-xs text-muted-foreground">{h.score.toFixed(4)}</span>
                  </div>
                  <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-xs text-muted-foreground">{h.text}</p>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <div className="border-b p-3">
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter documents…"
            className="max-w-xs"
            aria-label="Filter documents"
          />
        </div>
        <Table>
          <thead>
            <tr>
              <Th>Title</Th>
              <Th>Type</Th>
              <Th>Status</Th>
              <Th>Chunks</Th>
              <Th>Version</Th>
              <Th>Uploaded</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {docs.isLoading && (
              <tr>
                <Td colSpan={7}>
                  <Skeleton className="h-5" />
                </Td>
              </tr>
            )}
            {docs.data?.items.map((d) => (
              <tr key={d.id} className="hover:bg-accent/50">
                <Td>
                  <button className="text-left font-medium hover:underline" onClick={() => setViewing(d)}>
                    {d.title}
                  </button>
                  <div className="text-xs text-muted-foreground">{d.source}</div>
                </Td>
                <Td>
                  <Badge>{d.document_type}</Badge>
                </Td>
                <Td>
                  <Badge tone={STATUS[d.processing_status]}>{d.processing_status}</Badge>
                  {d.error && <div className="text-xs text-danger">{d.error}</div>}
                </Td>
                <Td className="tabular">{d.chunk_count}</Td>
                <Td>v{d.version}</Td>
                <Td className="text-muted-foreground">{fmtTime(d.uploaded_at, true)}</Td>
                <Td>
                  {operator && (
                    <div className="flex justify-end gap-1">
                      <Button size="icon" variant="ghost" aria-label="Reindex" onClick={() => reindex.mutate(d.id)}>
                        <RefreshCw />
                      </Button>
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label="Delete"
                        onClick={() => {
                          if (confirm(`Delete "${d.title}" and its vectors?`)) del.mutate(d.id);
                        }}
                      >
                        <Trash2 />
                      </Button>
                    </div>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        {docs.data?.items.length === 0 && (
          <EmptyState icon={<BookOpen />} title="No documents">
            Upload runbooks or run scripts/seed.py to index the bundled knowledge base.
          </EmptyState>
        )}
      </Card>
      <Dialog
        open={!!viewing}
        onOpenChange={(o) => !o && setViewing(null)}
        title={viewing?.title ?? ""}
        description={
          viewing
            ? `${viewing.mime_type} · sha256 ${viewing.content_hash.slice(0, 12)}… · ${String(viewing.meta.embedding_model ?? "not embedded")}`
            : undefined
        }
      >
        <div className="max-h-[60vh] space-y-2 overflow-y-auto scrollbar-thin">
          {chunks.data?.map((c) => (
            <div key={c.id} className="rounded-md border p-2 text-xs">
              <div className="mb-1 flex gap-2 text-muted-foreground">
                <span className="font-mono">#{c.ordinal}</span>
                <span className="truncate">{c.heading}</span>
                {c.page && <span>p.{c.page}</span>}
                <span className="ml-auto">{c.token_count} tok</span>
              </div>
              <p className="whitespace-pre-wrap">{c.text}</p>
            </div>
          ))}
        </div>
      </Dialog>
    </div>
  );
}
