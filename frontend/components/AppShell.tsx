"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Bot,
  CircleGauge,
  FileClock,
  GitBranch,
  Layers3,
  PlugZap,
  ScrollText,
  Settings2,
  ShieldCheck,
  Radar,
} from "lucide-react";
import type { ReactNode } from "react";

const NAVIGATION = [
  { href: "/", label: "Overview", icon: CircleGauge },
  { href: "/investigations", label: "Investigations", icon: Radar },
  { href: "/monitoring", label: "Infrastructure", icon: Activity },
  { href: "/logs", label: "Logs Explorer", icon: ScrollText },
  { href: "/traces", label: "Distributed Traces", icon: GitBranch },
  { href: "/github", label: "GitHub Activity", icon: Layers3 },
  { href: "/agents", label: "AI Agents", icon: Bot },
  { href: "/integrations", label: "Integrations", icon: PlugZap },
  { href: "/settings", label: "Settings", icon: Settings2 },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <div className="flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-64 flex-col border-r border-slate-800/80 bg-slate-950/80 px-3 py-5 backdrop-blur lg:flex">
        <Link href="/" className="mb-7 flex items-center gap-3 px-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-teal-500 text-slate-950 shadow-lg shadow-cyan-500/20">
            <ShieldCheck size={22} strokeWidth={2.4} />
          </span>
          <span>
            <span className="block text-sm font-bold tracking-wide text-white">SentinelOps</span>
            <span className="block text-[10px] uppercase tracking-[0.2em] text-slate-500">Autonomous SRE</span>
          </span>
        </Link>
        <nav className="space-y-1">
          {NAVIGATION.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition ${
                  active
                    ? "bg-cyan-500/10 text-cyan-300 ring-1 ring-inset ring-cyan-500/20"
                    : "text-slate-400 hover:bg-slate-800/50 hover:text-slate-100"
                }`}
              >
                <Icon size={17} />
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="mt-auto rounded-lg border border-slate-800 bg-slate-900/60 p-3 text-[11px] leading-relaxed text-slate-500">
          <FileClock className="mb-1 text-cyan-400" size={15} />
          All MCP calls are policy-checked through AgntID. Evidence is never fabricated.
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-10 flex h-16 items-center justify-between border-b border-slate-800/80 bg-slate-950/70 px-5 backdrop-blur lg:px-8">
          <div className="flex items-center gap-2 lg:hidden">
            <ShieldCheck className="text-cyan-400" size={20} />
            <span className="font-semibold text-white">SentinelOps</span>
          </div>
          <div className="hidden text-sm text-slate-400 lg:block">
            <span className="text-slate-300">Incident intelligence</span>
            <span className="mx-2 text-slate-700">/</span>
            {NAVIGATION.find((n) => (n.href === "/" ? pathname === "/" : pathname.startsWith(n.href)))?.label || "Workspace"}
          </div>
          <div className="flex items-center gap-3">
            <span className="chip border-emerald-500/30 bg-emerald-500/10 text-emerald-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Demo deployment
            </span>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-5 py-7 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
