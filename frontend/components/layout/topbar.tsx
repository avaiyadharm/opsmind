"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell, Building2, LogOut, Menu as MenuIcon, Moon, Search, Sun, User } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Tooltip } from "@/components/ui/overlays";
import { Badge, Input } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";
import { api } from "@/services/api";
import { useAuth } from "@/stores/auth";
import { useUI } from "@/stores/ui";

export function ThemeToggle() {
  const [dark, setDark] = useState(true);
  useEffect(() => {
    const root = document.documentElement;
    const observer = new MutationObserver(() => setDark(root.classList.contains("dark")));
    observer.observe(root, { attributes: true, attributeFilter: ["class"] });
    setDark(root.classList.contains("dark"));
    const media = matchMedia("(prefers-color-scheme: dark)");
    const sync = () => {
      try {
        const value = localStorage.getItem("opsmind-theme");
        if (value === "dark" || value === "light") return;
      } catch {
        // The system preference is still available.
      }
      root.classList.toggle("dark", media.matches);
    };
    media.addEventListener("change", sync);
    return () => {
      observer.disconnect();
      media.removeEventListener("change", sync);
    };
  }, []);
  const toggle = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    try {
      localStorage.setItem("opsmind-theme", next ? "dark" : "light");
    } catch {
      /* storage unavailable */
    }
    setDark(next);
  };
  return (
    <Tooltip content={dark ? "Switch to light mode" : "Switch to dark mode"}>
      <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme">
        {dark ? <Sun /> : <Moon />}
      </Button>
    </Tooltip>
  );
}

function ConnectionStatus() {
  const s = useUI((x) => x.wsStatus);
  const label = s === "open" ? "Live" : s === "connecting" ? "Connecting" : "Offline";
  return (
    <Tooltip content={s === "open" ? "Real-time updates connected" : "Real-time connection unavailable; data refreshes on navigation"}>
      <div className="hidden items-center gap-1.5 rounded-md border px-2 py-1 text-xs text-muted-foreground sm:flex" data-testid="ws-status">
        <span className={cn("h-2 w-2 rounded-full", s === "open" ? "bg-success" : s === "connecting" ? "animate-pulse2 bg-warning" : "bg-danger")} />
        {label}
      </div>
    </Tooltip>
  );
}

export function Topbar({ onMenu }: { onMenu: () => void }) {
  const router = useRouter();
  const me = useAuth((s) => s.me);
  const clear = useAuth((s) => s.clear);
  const unread = useUI((s) => s.unread);
  const clearUnread = useUI((s) => s.clearUnread);
  const [q, setQ] = useState("");
  const orgs = useQuery({ queryKey: ["orgs"], queryFn: () => api<{ id: string; name: string; role: string; current: boolean }[]>("/auth/organizations") });

  async function logout() {
    try {
      await api("/auth/logout", { method: "POST", json: {} });
    } finally {
      clear();
      router.replace("/login");
    }
  }

  function search(e: React.FormEvent) {
    e.preventDefault();
    const term = q.trim();
    if (!term) return;
    // Global search: incident titles, hosts and log messages share one entry point
    router.push(`/search?q=${encodeURIComponent(term)}`);
  }

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-background/80 px-4 backdrop-blur">
      <Button variant="ghost" size="icon" className="lg:hidden" onClick={onMenu} id="open-mobile-navigation" aria-label="Open navigation">
        <MenuIcon />
      </Button>
      <form onSubmit={search} className="relative max-w-sm flex-1">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search servers, incidents, logs…" className="pl-8" aria-label="Global search" />
      </form>
      <div className="ml-auto flex items-center gap-1.5">
        <ConnectionStatus />
        <Menu>
          <MenuTrigger asChild>
            <Button variant="ghost" size="sm" className="hidden md:inline-flex" aria-label="Organization">
              <Building2 />
              <span className="max-w-[160px] truncate">{me?.organization_name ?? "…"}</span>
            </Button>
          </MenuTrigger>
          <MenuContent>
            <MenuLabel>Organizations</MenuLabel>
            {(orgs.data ?? []).map((o) => (
              <MenuItem key={o.id} disabled={!o.current}>
                <Building2 /> {o.name}{" "}
                {o.current && (
                  <Badge tone="blue" className="ml-auto">
                    current
                  </Badge>
                )}
              </MenuItem>
            ))}
          </MenuContent>
        </Menu>
        <Tooltip content="Incidents">
          <Button variant="ghost" size="icon" asChild onClick={clearUnread} aria-label="Notifications">
            <Link href="/incidents" className="relative">
              <Bell />
              {unread > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-danger" data-testid="unread-dot" />}
            </Link>
          </Button>
        </Tooltip>
        <ThemeToggle />
        <Menu>
          <MenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="User menu">
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-primary/15 text-xs font-semibold text-primary">
                {me?.user.name?.[0]?.toUpperCase() ?? <User className="size-3" />}
              </div>
            </Button>
          </MenuTrigger>
          <MenuContent>
            <MenuLabel>
              <div className="font-medium text-foreground">{me?.user.name}</div>
              <div>{me?.user.email}</div>
              <Badge tone="blue" className="mt-1 capitalize">
                {me?.role}
              </Badge>
            </MenuLabel>
            <MenuSeparator />
            <MenuItem onSelect={() => router.push("/settings")}>
              <User /> Settings
            </MenuItem>
            <MenuItem
              onSelect={() => {
                try {
                  localStorage.removeItem("opsmind-theme");
                } catch {
                  /* storage unavailable */
                }
                document.documentElement.classList.toggle("dark", matchMedia("(prefers-color-scheme: dark)").matches);
              }}
            >
              <Sun /> Use system theme
            </MenuItem>
            <MenuItem onSelect={logout} className="text-danger">
              <LogOut /> Sign out
            </MenuItem>
          </MenuContent>
        </Menu>
      </div>
    </header>
  );
}
