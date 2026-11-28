"use client";

import Link from "next/link";
import { ArrowRight, Bot, CircleDot, PlugZap, ShieldAlert } from "lucide-react";
import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatCard, StatusChip } from "@/components/ui";

export default function OverviewPage() {
  const health = useApi(() => api.health());
  const investigations = useApi(() => api.investigations());
  const agents = useApi(() => api.agents());
  const integrations = useApi(() => api.integrations());
  const error = health.error || investigations.error || agents.error || integrations.error;

  const items = investigations.data || [];
  const active = items.filter((i) => i.status === "pending" || i.execution_status === "running").length;
  const critical = items.filter((i) => i.severity === "critical" && i.status !== "completed").length;
  const healthy = integrations.data
    ? [integrations.data.agntid, integrations.data.grafana, integrations.data.github, integrations.data.daytona].filter(
        (i) => i.state === "connected",
      ).length
    : 0;
  const availableAgents = (agents.data || []).filter((a) => a.tools_available.length > 0 || a.name.includes("orchestrator") || a.name.includes("analyst")).length;

  return (
    <div>
      <PageHeader
        title="Operations overview"
        description="Live status of investigations, agents and governance. Only confirmed data is shown — unavailable sources stay empty or explicitly degraded."
        action={
          <Link href="/investigations" className="btn-primary">
            Start investigation <ArrowRight size={15} />
          </Link>
        }
      />

      {error && <div className="mb-6"><ErrorState message={error} /></div>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard label="Total investigations" value={investigations.loading ? "—" : items.length} detail="Persisted in PostgreSQL" />
        <StatCard label="Active" value={active} detail="Queued or running" tone="cyan" />
        <StatCard label="Critical incidents" value={critical} detail="Not yet resolved" tone="rose" />
        <StatCard label="Healthy integrations" value={`${healthy} / 4`} detail="Connected after confirmed invocation" tone="teal" />
        <StatCard label="Available agents" value={`${availableAgents} / ${agents.data?.length || 7}`} detail="Specialist agent catalogue" tone="amber" />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Panel title="Recent investigations" hint="newest first" className="xl:col-span-2">
          {investigations.loading ? (
            <LoadingState />
          ) : items.length === 0 ? (
            <EmptyState
              title="No investigations yet"
              message="Create an investigation to see evidence-backed analysis here. No sample or fabricated incidents are shown."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="label">
                  <tr>
                    <th className="pb-3">Service</th>
                    <th className="pb-3">Severity</th>
                    <th className="pb-3">Status</th>
                    <th className="pb-3">Confidence</th>
                    <th className="pb-3"></th>
                  </tr>
                </thead>
                <tbody>
                  {items.slice(0, 10).map((item) => (
                    <tr key={item.investigation_id} className="border-t border-slate-800/60">
                      <td className="py-3 font-medium text-slate-200">{item.affected_service}</td>
                      <td className="py-3 text-slate-400">{item.severity}</td>
                      <td className="py-3"><StatusChip state={item.execution_status} /></td>
                      <td className="py-3 text-slate-400">{item.confidence}</td>
                      <td className="py-3 text-right">
                        <Link href={`/investigations/${item.investigation_id}`} className="text-cyan-400 hover:text-cyan-300">
                          <ArrowRight size={16} />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Governance & runtime" hint="AgntID is mandatory">
          {integrations.loading ? (
            <LoadingState />
          ) : (
            <div className="space-y-3">
              {integrations.data && [integrations.data.agntid, integrations.data.grafana, integrations.data.github, integrations.data.daytona].map((item) => (
                <div key={item.name} className="flex items-center justify-between gap-3 rounded-lg border border-slate-800/70 px-3 py-2.5">
                  <span className="flex items-center gap-2 text-sm capitalize text-slate-300">
                    {item.name === "agntid" ? <ShieldAlert size={15} className="text-cyan-400" /> : <PlugZap size={15} className="text-slate-500" />}
                    {item.name}
                  </span>
                  <StatusChip state={item.state} />
                </div>
              ))}
              <div className="flex items-center justify-between rounded-lg border border-slate-800/70 px-3 py-2.5 text-sm">
                <span className="flex items-center gap-2 text-slate-300"><Bot size={15} className="text-slate-500" /> Agents</span>
                <span className="text-slate-400">{agents.data?.length ?? "—"} configured</span>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-slate-800/70 px-3 py-2.5 text-sm">
                <span className="flex items-center gap-2 text-slate-300"><CircleDot size={15} className="text-slate-500" /> LLM enrichment</span>
                <span className="text-slate-400">{health.data?.llm_configured ? "configured" : "not configured"}</span>
              </div>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
