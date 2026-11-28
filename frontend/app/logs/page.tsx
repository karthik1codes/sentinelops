"use client";

import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { EvidenceItem } from "@/lib/types";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatCard } from "@/components/ui";

export default function LogsPage() {
  const loader = async () => {
    const investigations = await api.investigations();
    const groups = await Promise.all(investigations.map((item) => api.evidence(item.investigation_id)));
    return groups.flat().filter((item) => item.tool_name.includes("loki") || item.source === "loki");
  };
  const { data, error, loading } = useApi<EvidenceItem[]>(loader);
  const exceptions = (data || []).filter((item) => /exception|traceback|error/i.test(item.description));

  return (
    <div>
      <PageHeader title="Logs explorer" description="Log evidence returned by approved Loki tools through AgntID. Missing data is never presented as 'no errors'." />
      {error && <ErrorState message={error} />}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Log evidence" value={loading ? "—" : data?.length || 0} />
        <StatCard label="Error-like entries" value={exceptions.length} tone="rose" />
        <StatCard label="Available Loki tools" value="discovery-dependent" tone="amber" />
      </div>
      <div className="mt-6">
        <Panel title="Log entries" hint="verbatim excerpts">
          {loading ? <LoadingState /> : error ? null : (data?.length ?? 0) === 0 ? (
            <EmptyState
              title="No log entries available"
              message="No Loki query tool is currently discovered and approved through AgntID. This is an honest empty state, not a claim that no errors occurred."
            />
          ) : (
            <div className="space-y-2">
              {data?.map((item) => (
                <div key={item.evidence_id} className="rounded-lg border border-slate-800 p-3 font-mono text-xs">
                  <div className="flex justify-between gap-3">
                    <span className="text-cyan-300">{item.service || "unknown-service"}</span>
                    <span className="text-slate-600">{item.timestamp}</span>
                  </div>
                  <p className="mt-2 whitespace-pre-wrap break-words text-slate-300">{item.raw_reference}</p>
                  <p className="mt-2 text-[10px] text-slate-600">{item.tool_name} · {item.evidence_id}</p>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
