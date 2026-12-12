"use client";

import { OpsMindLogo } from "@/components/layout/opsmind-logo";
import { BellRing, Bot, BookOpen, BrainCircuit, Cpu, LayoutDashboard, LineChart, Network, ScrollText, Server, Settings, Siren } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

export const NAV = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/servers", label: "Servers", icon: Server },
  { href: "/metrics", label: "Live Metrics", icon: LineChart },
  { href: "/processes", label: "Processes", icon: Cpu },
  { href: "/logs", label: "Logs", icon: ScrollText },
  { href: "/incidents", label: "Incidents", icon: Siren },
  { href: "/service-map", label: "Service Map", icon: Network },
  { href: "/assistant", label: "AI Assistant", icon: Bot },
  { href: "/knowledge", label: "Knowledge Base", icon: BookOpen },
  { href: "/ml", label: "ML Analytics", icon: BrainCircuit },
  { href: "/alerts", label: "Alert Rules", icon: BellRing },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname();
  return (
    <nav className="flex h-full flex-col overflow-y-auto px-3 py-4" aria-label="Main">
      <Link href="/overview" className="mb-4 flex min-h-10 shrink-0 items-center gap-2 px-2 py-1" onClick={onNavigate}>
        <OpsMindLogo />
      </Link>
      {[
        { label: "Infrastructure", links: NAV.slice(0, 5) },
        { label: "Investigation", links: NAV.slice(5, 10) },
        { label: "Administration", links: NAV.slice(10) },
      ].map((group) => (
        <div key={group.label} className="mb-4 space-y-0.5">
          <p className="mb-1 px-2.5 text-xs font-medium text-muted-foreground">{group.label}</p>
          {group.links.map(({ href, label, icon: Icon }) => {
            const active = path === href || path.startsWith(`${href}/`);
            return (
              <Link
                key={href}
                href={href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-foreground",
                  active && "bg-accent font-semibold text-foreground ring-1 ring-inset ring-primary/20",
                )}
              >
                <Icon className={cn("size-4", active && "text-primary")} />
                {label}
              </Link>
            );
          })}
        </div>
      ))}
      <div className="mt-auto rounded-md border border-dashed p-2.5 text-[11px] leading-4 text-muted-foreground">
        AI output is advisory. Diagnoses are hypotheses that require human review.
      </div>
    </nav>
  );
}
