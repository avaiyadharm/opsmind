"use client";

import { motion, useReducedMotion } from "framer-motion";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import * as Dialog from "@radix-ui/react-dialog";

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
  const reduceMotion = useReducedMotion();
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
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 border-r bg-panel lg:block">
        <Sidebar />
      </aside>
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-md focus:bg-panel focus:p-3">
        Skip to content
      </a>
      <Dialog.Root open={mobileNav} onOpenChange={setMobileNav}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-black/55 lg:hidden" />
          <Dialog.Content
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              document.getElementById("open-mobile-navigation")?.focus();
            }}
            className="fixed inset-y-0 left-0 z-50 w-64 max-w-[85vw] border-r bg-panel lg:hidden"
          >
            <Dialog.Title className="sr-only">Main navigation</Dialog.Title>
            <Dialog.Description className="sr-only">Choose an OpsMind workspace.</Dialog.Description>
            <Dialog.Close className="absolute right-3 top-6 rounded p-1 text-sm text-muted-foreground hover:bg-accent" aria-label="Close navigation">
              ×
            </Dialog.Close>
            <Sidebar onNavigate={() => setMobileNav(false)} />
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onMenu={() => setMobileNav(true)} />
        <motion.main
          id="main-content"
          tabIndex={-1}
          initial={reduceMotion ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: reduceMotion ? 0 : 0.15 }}
          className="mx-auto w-full max-w-[1600px] flex-1 p-4 md:p-6 xl:p-8"
        >
          {children}
        </motion.main>
      </div>
    </div>
  );
}
