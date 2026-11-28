"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { EvidenceItem } from "@/lib/types";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatCard } from "@/components/ui";

export default function MonitoringPage() {
  const loader = async () => {
    const investigations = await api.investigations();
    const groups = await Promise.all(investigations.map((item) => api.evidence(item.investigation_id)));
    return groups.flat();
  };
  const { data, error, loading } = useApi<EvidenceItem[]>(loader);

  const metrics = (data || []).filter((item) => item.tool_name.includes("prometheus") || item.description.toLowerCase().includes("rate"));
  const bySource = Object.entries(
    (data || []).reduce<Record<string, number>>((acc, item) => {
      acc[item.source] = (acc[item.source] || 0) + 1;
      return acc;
    }, {}),
  ).map(([source, count]) => ({ source, count }));

  return (
    <div>
      <PageHeader title="Infrastructure monitoring" description="Evidence collected from Prometheus, Loki and dashboards through AgntID. Nothing here is simulated." />
      {error && <ErrorState message={error} />}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Evidence items" value={loading ? "—" : data?.length || 0} />
        <StatCard label="Metric observations" value={metrics.length} tone="teal" />
        <StatCard label="Sources" value={bySource.length} tone="amber" />
      </div>
      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_1fr]">
        <Panel title="Evidence by source" hint="confirmed tool calls only">
          {loading ? <LoadingState /> : bySource.length === 0 ? (
            <EmptyState title="No telemetry evidence" message="No Prometheus or Loki query has returned confirmed data through AgntID." />
          ) : (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={bySource}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="source" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={{ background: "#0f172a", border: "1px solid #334155", borderRadius: 8, fontSize: 12 }} />
                  <Bar dataKey="count" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Panel>
        <Panel title="Metric observations" hint="verbatim tool facts">
          {loading ? <LoadingState /> : metrics.length === 0 ? (
            <EmptyState title="No metric series returned" message="Prometheus tools are not exposed or invocable in this AgntID deployment." />
          ) : (
            <div className="max-h-96 space-y-2 overflow-y-auto">
              {metrics.map((item) => (
                <div key={item.evidence_id} className="rounded border border-slate-800 p-3 text-xs text-slate-300">
                  {item.description}
                  <p className="mt-1 text-[10px] text-slate-600">{item.timestamp} · {item.tool_name}</p>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
