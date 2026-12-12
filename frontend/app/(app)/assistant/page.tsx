"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot, Send, Sparkles, User, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { Button } from "@/components/ui/button";
import { Badge, Card, PageHeader, Select, Textarea } from "@/components/ui/primitives";
import { useServerList } from "@/hooks/useServers";
import { api } from "@/services/api";
import type { EvidenceRef } from "@/types/api";

interface Msg {
  role: "user" | "assistant";
  content: string;
  evidence?: EvidenceRef[];
  tools?: string[];
  model?: string;
  insufficient?: boolean;
  mode?: string;
  fallback?: string;
  error?: boolean;
}
const SUGGESTIONS = [
  "Why did server CPU utilization increase?",
  "What happened during the last incident?",
  "Which processes are consuming the most memory?",
  "Have similar incidents occurred previously?",
  "What documentation is relevant to No space left on device?",
  "What should an administrator investigate next?",
];
interface ChatResponse {
  answer: string;
  evidence: EvidenceRef[];
  tools_used: string[];
  model_name: string;
  insufficient_evidence: boolean;
  mode?: string;
  fallback_reason?: string | null;
}

export default function AssistantPage() {
  const servers = useServerList();
  const [serverId, setServerId] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const active = useRef<AbortController | null>(null);
  const provider = useQuery({
    queryKey: ["assistant-provider"],
    queryFn: ({ signal }) => api<{ provider: string; model: string; healthy: boolean }>("/ai/status", { signal }),
    staleTime: 30_000,
    retry: false,
  });
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "auto" });
  }, [msgs]);

  function clear() {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setMsgs([]);
  }

  async function ask(text: string) {
    if (!text.trim() || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    const history = msgs
      .filter((msg) => msg.role === "user" || (msg.mode === "general" && !msg.fallback))
      .slice(-10)
      .map(({ role, content }) => ({ role, content }));
    setMsgs((m) => [...m, { role: "user", content: text }, { role: "assistant", content: "" }]);
    setInput("");
    setBusy(true);
    const timer = window.setTimeout(() => controller.abort(), 50_000);
    try {
      const reply = await api<ChatResponse>("/ai/chat", {
        method: "POST",
        signal: controller.signal,
        json: { message: text, history, server_id: serverId || null },
      });
      if (active.current !== controller) return;
      setMsgs((m) => [
        ...m.slice(0, -1),
        {
          role: "assistant",
          content: reply.answer,
          evidence: reply.evidence,
          tools: reply.tools_used,
          model: reply.model_name,
          mode: reply.mode,
          fallback: reply.fallback_reason ?? undefined,
          insufficient: reply.insufficient_evidence,
        },
      ]);
    } catch (e) {
      if (active.current !== controller) return;
      const message = controller.signal.aborted
        ? "The request timed out. Try again or narrow the question to one server."
        : e instanceof Error
          ? e.message
          : "The assistant could not complete this request.";
      setMsgs((m) => [...m.slice(0, -1), { role: "assistant", content: message, error: true }]);
    } finally {
      window.clearTimeout(timer);
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <div className="flex h-[calc(100dvh-6rem)] min-h-[480px] flex-col">
      <PageHeader
        title="AI assistant"
        description="Investigate telemetry, incidents and runbooks using read-only tools."
        actions={
          <>
            {provider.data && (
              <Badge tone={provider.data.healthy ? "neutral" : "warning"} title={provider.data.model}>
                {provider.data.provider === "deterministic" ? "Local rules" : provider.data.healthy ? provider.data.model : "Model unavailable"}
              </Badge>
            )}
            <Select
              value={serverId}
              onChange={(e) => {
                clear();
                setServerId(e.target.value);
              }}
              aria-label="Server scope"
            >
              <option value="">All servers</option>
              {servers.data?.items.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.hostname}
                </option>
              ))}
            </Select>
            <Button variant="ghost" size="sm" onClick={clear}>
              Clear
            </Button>
          </>
        }
      />
      <Card className="flex min-h-0 flex-1 flex-col">
        <div role="log" aria-label="Conversation" className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 scrollbar-thin">
          {msgs.length === 0 && (
            <div className="mx-auto max-w-2xl py-8 text-center">
              <Sparkles className="mx-auto size-8 text-violet" />
              <p className="mt-2 text-sm font-medium">Ask about your infrastructure</p>
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    onClick={() => ask(s)}
                    className="rounded-md border p-2.5 text-left text-sm text-muted-foreground hover:bg-accent hover:text-foreground"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} className="flex gap-3" data-testid={`msg-${m.role}`}>
              <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${m.role === "user" ? "bg-accent" : "bg-violet/15 text-violet"}`}>
                {m.role === "user" ? <User className="size-4" /> : <Bot className="size-4" />}
              </div>
              <div className="min-w-0 flex-1">
                {m.role === "assistant" && m.content === "" && busy && i === msgs.length - 1 ? (
                  <p role="status" className="text-sm text-muted-foreground">
                    Preparing your answer…
                  </p>
                ) : (
                  <div className={`markdown break-words text-sm ${m.error ? "text-danger" : ""}`}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                  </div>
                )}
                {m.role === "assistant" && m.model && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge tone="violet">{m.model}</Badge>
                    {m.mode && <Badge>{m.mode}</Badge>}
                    {m.fallback && <Badge tone="warning">Fallback</Badge>}
                    {m.insufficient && <Badge tone="warning">insufficient evidence</Badge>}
                    {m.tools?.map((t) => (
                      <Badge key={t}>
                        <Wrench className="size-3" /> {t}
                      </Badge>
                    ))}
                  </div>
                )}
                {m.evidence && m.evidence.length > 0 && (
                  <details className="mt-3 rounded-lg border bg-muted/35 p-3 text-xs">
                    <summary className="cursor-pointer text-muted-foreground">Sources ({m.evidence.length})</summary>
                    <ul className="mt-1 space-y-1">
                      {m.evidence.map((e) => (
                        <li key={e.id}>
                          <span className="font-mono text-primary">[{e.id}]</span> <span className="font-medium">{e.title}</span>{" "}
                          <span className="text-muted-foreground">— {e.content.slice(0, 160)}</span>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          ))}
          <div ref={end} />
        </div>
        <form
          className="flex gap-2 border-t p-3"
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
        >
          <Textarea
            rows={1}
            maxLength={4000}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question…"
            aria-label="Message"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                ask(input);
              }
            }}
            className="min-h-[38px] resize-none"
          />
          <Button type="submit" disabled={busy || !input.trim()} aria-label="Send">
            <Send />
          </Button>
        </form>
      </Card>
    </div>
  );
}
