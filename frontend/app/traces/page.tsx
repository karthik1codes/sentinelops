"use client";

import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { InvestigationDetail } from "@/lib/types";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";

export default function TracesPage() {
  const loader = async () => {
    const investigations = await api.investigations();
    const details = await Promise.all(investigations.map((item) => api.investigation(item.investigation_id)));
    return details
      .map((detail) => detail.report?.traces || detail.findings?.tracing_agent)
      .filter((item): item is NonNullable<typeof item> => Boolean(item));
  };
  const { data, error, loading } = useApi(loader);

  return (
    <div>
      <PageHeader title="Distributed traces" description="Tempo is optional. No trace is shown unless an approved Tempo MCP tool actually returned it." />
      {error && <ErrorState message={error} />}
      <Panel title="Trace findings" hint="optional integration">
        {loading ? <LoadingState /> : (data?.length ?? 0) === 0 ? (
          <EmptyState
            title="Tempo is not configured"
            message="No Tempo MCP tool is exposed by AgntID. SentinelOps marks tracing as skipped and invents no spans, services or durations."
          />
        ) : (
          <div className="space-y-3">
            {data?.map((finding, index) => (
              <div key={index} className="rounded-lg border border-slate-800 p-4">
                <div className="flex justify-between gap-3">
                  <p className="text-sm text-slate-200">{finding.summary}</p>
                  <span className="text-xs text-slate-500">{finding.status}</span>
                </div>
                {finding.missing_data.map((item, i) => <p key={i} className="mt-2 text-xs text-amber-200/70">• {item}</p>)}
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}
