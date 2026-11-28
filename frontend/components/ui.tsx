"use client";

import type { ReactNode } from "react";
import { AlertTriangle, Inbox } from "lucide-react";
import { confidenceColor, stateColor } from "@/lib/api";

export function PageHeader({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">{title}</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-500">{description}</p>
      </div>
      {action}
    </div>
  );
}

export function Panel({ title, hint, children, className = "", action }: { title: string; hint?: string; children: ReactNode; className?: string; action?: ReactNode }) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-header">
        <h2 className="text-sm font-semibold text-slate-200">{title}</h2>
        <div className="flex items-center gap-3">
          {hint && <span className="text-[11px] text-slate-500">{hint}</span>}
          {action}
        </div>
      </div>
      <div className="p-5">{children}</div>
    </section>
  );
}

export function StatCard({ label, value, detail, tone = "cyan" }: { label: string; value: string | number; detail?: string; tone?: "cyan" | "teal" | "amber" | "rose" }) {
  const tones = {
    cyan: "from-cyan-500/15 text-cyan-300",
    teal: "from-teal-500/15 text-teal-300",
    amber: "from-amber-500/15 text-amber-300",
    rose: "from-rose-500/15 text-rose-300",
  };
  return (
    <div className={`panel bg-gradient-to-br ${tones[tone]} to-transparent p-5`}>
      <p className="label">{label}</p>
      <p className="mt-3 text-3xl font-semibold text-white">{value}</p>
      {detail && <p className="mt-2 text-xs text-slate-500">{detail}</p>}
    </div>
  );
}

export function StatusChip({ state }: { state: string }) {
  return <span className={`chip ${stateColor(state)}`}>{state}</span>;
}

export function ConfidenceChip({ value }: { value: string }) {
  return <span className={`chip ${confidenceColor(value)}`}>{value}</span>;
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-slate-800 px-6 py-10 text-center">
      <Inbox className="text-slate-600" size={26} />
      <p className="text-sm font-medium text-slate-300">{title}</p>
      <p className="max-w-md text-xs leading-relaxed text-slate-500">{message}</p>
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
      <AlertTriangle className="mt-0.5 shrink-0" size={17} />
      <div>
        <p className="font-medium">Unable to load live data</p>
        <p className="mt-1 text-xs text-rose-200/70">{message}</p>
      </div>
    </div>
  );
}

export function LoadingState() {
  return (
    <div className="space-y-3">
      <div className="h-4 w-1/3 animate-pulse rounded bg-slate-800" />
      <div className="h-4 w-2/3 animate-pulse rounded bg-slate-800/70" />
      <div className="h-4 w-1/2 animate-pulse rounded bg-slate-800/50" />
    </div>
  );
}

export function DataRow({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800/60 py-2.5 last:border-0">
      <span className="label pt-0.5">{label}</span>
      <span className="max-w-[70%] text-right text-sm text-slate-300">{value}</span>
    </div>
  );
}
