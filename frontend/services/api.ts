import { useAuth } from "@/stores/auth";
import type { Tokens } from "@/types/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public details?: unknown,
  ) {
    super(message);
  }
}

let refreshing: Promise<string | null> | null = null;

/** Single-flight refresh: concurrent 401s wait for one refresh call. */
export async function refreshAccessToken(): Promise<string | null> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const r = await fetch("/api/v1/auth/refresh", {
          signal: AbortSignal.timeout(7_000),
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        if (!r.ok) return null;
        const t = (await r.json()) as Tokens;
        useAuth.getState().setToken(t.access_token);
        return t.access_token;
      } catch {
        return null;
      } finally {
        setTimeout(() => (refreshing = null), 0);
      }
    })();
  }
  return refreshing;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}, retry = true): Promise<T> {
  const token = useAuth.getState().accessToken;
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  const r = await fetch(`/api/v1${path}`, { ...init, headers, body, credentials: "include" });
  if (r.status === 401 && retry && !path.startsWith("/auth/login")) {
    const t = await refreshAccessToken();
    init.signal?.throwIfAborted();
    if (t) return api<T>(path, init, false);
    useAuth.getState().clear();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) window.location.href = "/login";
  }
  if (!r.ok) {
    let msg = `HTTP ${r.status}`;
    let details: unknown;
    try {
      const j = await r.json();
      msg = j?.error?.message ?? j?.detail ?? msg;
      details = j?.error?.details;
      if (Array.isArray(details) && details[0]?.msg) msg = `${msg}: ${details.map((d: { msg: string }) => d.msg).join("; ")}`;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(r.status, msg, details);
  }
  if (r.status === 204) return undefined as T;
  return (await r.json()) as T;
}

export const qs = (params: Record<string, string | number | boolean | undefined | null | string[]>) => {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => u.append(k, x));
    else u.set(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : "";
};
