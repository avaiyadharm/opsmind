"use client";

import { AnimatePresence, motion } from "framer-motion";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { Skeleton } from "@/components/ui/primitives";
import { useLiveConnection } from "@/hooks/useLive";
import { api, refreshAccessToken } from "@/services/api";
import { useAuth } from "@/stores/auth";
import type { Me } from "@/types/api";

/** Protected shell: restores the session from the httpOnly refresh cookie, then loads /auth/me. */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const { accessToken, me, ready, setMe, setReady } = useAuth();
  const [mobileNav, setMobileNav] = useState(false);
  useLiveConnection();

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const token = accessToken ?? (await refreshAccessToken());
      if (!token) {
        router.replace("/login");
        return;
      }
      if (!me) {
        try {
          const m = await api<Me>("/auth/me");
          if (!cancelled) setMe(m);
        } catch {
          router.replace("/login");
          return;
        }
      }
      if (!cancelled) setReady(true);
    })();
    return () => {
      cancelled = true;
    };
  }, [accessToken, me, router, setMe, setReady]);

  if (!ready || !me) {
    return (
      <div className="flex min-h-screen">
        <div className="hidden w-60 border-r p-3 lg:block">
          <Skeleton className="mb-6 h-7 w-32" />
          {Array.from({ length: 10 }).map((_, i) => (
            <Skeleton key={i} className="mb-2 h-7 w-full" />
          ))}
        </div>
        <div className="flex-1 p-6">
          <Skeleton className="mb-4 h-8 w-64" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r bg-panel/50 lg:block">
        <Sidebar />
      </aside>
      {mobileNav && (
        <div className="fixed inset-0 z-40 lg:hidden" onClick={() => setMobileNav(false)}>
          <div className="absolute inset-0 bg-black/50" />
          <aside className="absolute left-0 top-0 h-full w-64 border-r bg-panel" onClick={(e) => e.stopPropagation()}>
            <Sidebar onNavigate={() => setMobileNav(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onMenu={() => setMobileNav(true)} />
        <AnimatePresence mode="wait">
          <motion.main key={path} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.15 }} className="flex-1 p-4 md:p-6">
            {children}
          </motion.main>
        </AnimatePresence>
      </div>
    </div>
  );
}
