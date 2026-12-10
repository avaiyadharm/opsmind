"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { subscribeLive } from "@/hooks/useLive";
import { api, qs } from "@/services/api";
import type { MetricPoint } from "@/types/api";

const MAX_LIVE = 720; // bounded client-side buffer (1 h at 5 s)

/** Historical series from REST + incremental live points from the WebSocket. */
export function useServerSeries(serverId: string | undefined, range: Record<string, string | number>, live: boolean) {
  const history = useQuery({
    queryKey: ["history", serverId, range],
    queryFn: () => api<{ points: MetricPoint[]; bucket_seconds: number }>(`/metrics/history${qs({ server_id: serverId, ...range })}`),
    enabled: !!serverId,
  });
  const [livePts, setLive] = useState<MetricPoint[]>([]);
  useEffect(() => setLive([]), [serverId, range]);
  useEffect(() => {
    if (!live || !serverId) return;
    return subscribeLive((msg) => {
      if (msg.type === "metrics.ingested" && msg.data.server_id === serverId) {
        const pts = msg.data.points as MetricPoint[];
        setLive((prev) => [...prev, ...pts].slice(-MAX_LIVE));
      }
      if (msg.type === "anomaly.detected" && msg.data.server_id === serverId) {
        const t = msg.data.t as string;
        setLive((prev) => prev.map((p) => (Math.abs(new Date(p.t).getTime() - new Date(t).getTime()) < 1000 ? { ...p, anomaly: true } : p)));
      }
    });
  }, [live, serverId]);
  const data = useMemo(() => {
    const base = history.data?.points ?? [];
    const lastT = base.length ? new Date(base[base.length - 1].t).getTime() : 0;
    return [...base, ...livePts.filter((p) => new Date(p.t).getTime() > lastT)];
  }, [history.data, livePts]);
  return { data, history, bucket: history.data?.bucket_seconds };
}
