"use client";

import { Bot, Send, Sparkles, User, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { Button } from "@/components/ui/button";
import { Badge, Card, PageHeader, Select, Textarea } from "@/components/ui/primitives";
import { useServerList } from "@/hooks/useServers";
import { useAuth } from "@/stores/auth";
import type { EvidenceRef } from "@/types/api";

interface Msg {
  role: "user" | "assistant";
  content: string;
  evidence?: EvidenceRef[];
  tools?: string[];
  model?: string;
  insufficient?: boolean;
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
const STORE_KEY = "opsmind-chat";

export default function AssistantPage() {
  const servers = useServerList();
  const [serverId, setServerId] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    try {
      setMsgs(JSON.parse(sessionStorage.getItem(STORE_KEY) ?? "[]"));
    } catch {
      /* ignore */
    }
  }, []);
  useEffect(() => {
    try {
      sessionStorage.setItem(STORE_KEY, JSON.stringify(msgs.slice(-30)));
    } catch {
      /* ignore */
    }
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs]);

  async function ask(text: string) {
    if (!text.trim() || busy) return;
    const history = msgs.map(({ role, content }) => ({ role, content }));
    setMsgs((m) => [...m, { role: "user", content: text }, { role: "assistant", content: "" }]);
    setInput("");
    setBusy(true);
    try {
      // NDJSON streaming: meta line, then text deltas
      const r = await fetch("/api/v1/ai/chat", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${useAuth.getState().accessToken}` },
        body: JSON.stringify({ message: text, history, server_id: serverId || null, stream: true }),
      });
      if (!r.ok || !r.body) throw new Error((await r.json().catch(() => null))?.error?.message ?? `HTTP ${r.status}`);
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          const ev = JSON.parse(line);
          setMsgs((m) => {
            const copy = [...m];
            const last = { ...copy[copy.length - 1] };
            if (ev.type === "meta")
              Object.assign(last, { evidence: ev.evidence, tools: ev.tools_used, model: ev.model_name, insufficient: ev.insufficient_evidence });
            if (ev.type === "delta") last.content += ev.text;
            copy[copy.length - 1] = last;
            return copy;
          });
        }
      }
    } catch (e) {
      setMsgs((m) => [...m.slice(0, -1), { role: "assistant", content: `Request failed: ${e instanceof Error ? e.message : "unknown error"}`, error: true }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex h-[calc(100dvh-6rem)] min-h-[480px] flex-col">
      <PageHeader
        title="AI assistant"
        description="Investigate telemetry, incidents and runbooks using read-only tools."
        actions={
          <>
            <Select value={serverId} onChange={(e) => setServerId(e.target.value)} aria-label="Server scope">
              <option value="">All servers</option>
              {servers.data?.items.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.hostname}
                </option>
              ))}
            </Select>
            <Button variant="ghost" size="sm" onClick={() => setMsgs([])}>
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
                  <div className="flex gap-1 pt-2">
                    {[0, 1, 2].map((d) => (
                      <span key={d} className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted-foreground" style={{ animationDelay: `${d * 120}ms` }} />
                    ))}
                  </div>
                ) : (
                  <div className={`markdown break-words text-sm ${m.error ? "text-danger" : ""}`}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                  </div>
                )}
                {m.role === "assistant" && m.model && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge tone="violet">{m.model}</Badge>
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
