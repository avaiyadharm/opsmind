import { create } from "zustand";

import type { Me } from "@/types/api";

/** Access token lives in memory only (not localStorage) to limit XSS exposure; the
 * refresh token is an httpOnly cookie handled by the browser. */
interface AuthState {
  accessToken: string | null;
  me: Me | null;
  ready: boolean;
  setToken: (t: string | null) => void;
  setMe: (m: Me | null) => void;
  setReady: (r: boolean) => void;
  clear: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  accessToken: null,
  me: null,
  ready: false,
  setToken: (accessToken) => set({ accessToken }),
  setMe: (me) => set({ me }),
  setReady: (ready) => set({ ready }),
  clear: () => set({ accessToken: null, me: null }),
}));

export const can = (role: string | undefined, needed: "viewer" | "operator" | "admin") => {
  const rank = { viewer: 0, operator: 1, admin: 2 } as const;
  return role ? rank[role as keyof typeof rank] >= rank[needed] : false;
};
