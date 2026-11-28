"use client";

import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatCard } from "@/components/ui";

export default function GitHubPage() {
  const loader = async () => {
    const investigations = await api.investigations();
    const details = await Promise.all(investigations.map((item) => api.investigation(item.investigation_id)));
    return details
      .map((detail) => detail.report?.github_changes || detail.findings?.github_agent)
      .filter((item): item is NonNullable<typeof item> => Boolean(item));
  };
  const { data, error, loading } = useApi(loader);
  const observations = data?.flatMap((finding) => finding.observations) || [];

  return (
    <div>
      <PageHeader title="GitHub activity" description="Read-only commit, PR, issue and workflow evidence through approved AgntID tools." />
      {error && <ErrorState message={error} />}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="GitHub findings" value={loading ? "—" : data?.length || 0} />
        <StatCard label="Observations" value={observations.length} tone="teal" />
        <StatCard label="Access mode" value="read-only" tone="amber" />
      </div>
      <div className="mt-6">
        <Panel title="Repository evidence" hint="no write operations are possible">
          {loading ? <LoadingState /> : observations.length === 0 ? (
            <EmptyState
              title="No GitHub evidence"
              message="No GitHub MCP server is mounted in AgntID, or no repository was configured. No commits or deployments are inferred."
            />
          ) : (
            <div className="space-y-2">
              {observations.map((item, i) => (
                <div key={i} className="rounded border border-slate-800 p-3 text-xs text-slate-300">{item}</div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
