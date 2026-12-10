"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { toast } from "sonner";

import { useAuth } from "@/stores/auth";
import { useUI } from "@/stores/ui";

type Listener = (msg: LiveMessage) => void;
export interface LiveMessage {
  type: string;
  ts: string;
  data: Record<string, unknown>;
}

const listeners = new Set<Listener>();
export function subscribeLive(fn: Listener) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

function wsUrl() {
  if (process.env.NEXT_PUBLIC_WS_URL) return process.env.NEXT_PUBLIC_WS_URL;
  const { protocol, hostname } = window.location;
  return `${protocol === "https:" ? "wss" : "ws"}://${hostname}:8000/ws/live`;
}

/** One authenticated WebSocket per tab. Reconnects with capped exponential backoff + jitter,
 * re-authenticates with the current access token, and invalidates React Query caches
 * on incident events so lists refresh without polling. */
export function useLiveConnection() {
  const token = useAuth((s) => s.accessToken);
  const setStatus = useUI((s) => s.setWsStatus);
  const bump = useUI((s) => s.bumpUnread);
  const qc = useQueryClient();
  const attempt = useRef(0);

  useEffect(() => {
    if (!token) return;
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;

    const connect = () => {
      setStatus("connecting");
      ws = new WebSocket(wsUrl());
      ws.onopen = () => ws?.send(JSON.stringify({ type: "auth", token: useAuth.getState().accessToken }));
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data) as LiveMessage;
        if (msg.type === "ready") {
          attempt.current = 0;
          setStatus("open");
          return;
        }
        if (msg.type === "ping") return;
        listeners.forEach((l) => l(msg));
        if (msg.type === "incident.created") {
          bump();
          const d = msg.data as { title?: string; severity?: string };
          toast.warning(`New ${d.severity} incident`, { description: d.title });
        }
        if (msg.type.startsWith("incident.")) {
          qc.invalidateQueries({ queryKey: ["incidents"] });
          qc.invalidateQueries({ queryKey: ["incident"] });
          qc.invalidateQueries({ queryKey: ["summary"] });
        }
        if (msg.type === "server.status") qc.invalidateQueries({ queryKey: ["servers"] });
        if (msg.type === "agent.heartbeat") qc.invalidateQueries({ queryKey: ["agents"] });
      };
      ws.onclose = (ev) => {
        setStatus("closed");
        if (stopped) return;
        if (ev.code === 4401) {
          // token rejected: let the API client refresh it, then retry
          import("@/services/api").then((m) => m.refreshAccessToken());
        }
        const delay = Math.min(30_000, 1000 * 2 ** attempt.current) * (0.5 + Math.random() / 2);
        attempt.current++;
        timer = setTimeout(connect, delay);
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [token, setStatus, bump, qc]);
}
