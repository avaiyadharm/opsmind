import { create } from "zustand";

export const RANGES = [
  { key: "15m", label: "Last 15 minutes", minutes: 15 },
  { key: "1h", label: "Last hour", minutes: 60 },
  { key: "24h", label: "Last 24 hours", minutes: 1440 },
  { key: "7d", label: "Last 7 days", minutes: 10080 },
] as const;

export type WsStatus = "connecting" | "open" | "closed";

interface UIState {
  rangeMinutes: number;
  customRange: { start: string; end: string } | null;
  wsStatus: WsStatus;
  unread: number;
  setRange: (m: number) => void;
  setCustomRange: (r: { start: string; end: string } | null) => void;
  setWsStatus: (s: WsStatus) => void;
  bumpUnread: () => void;
  clearUnread: () => void;
}

export const useUI = create<UIState>((set) => ({
  rangeMinutes: 60,
  customRange: null,
  wsStatus: "closed",
  unread: 0,
  setRange: (rangeMinutes) => set({ rangeMinutes, customRange: null }),
  setCustomRange: (customRange) => set({ customRange }),
  setWsStatus: (wsStatus) => set({ wsStatus }),
  bumpUnread: () => set((s) => ({ unread: s.unread + 1 })),
  clearUnread: () => set({ unread: 0 }),
}));
