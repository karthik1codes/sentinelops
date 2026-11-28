"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { InvestigationForm } from "@/components/InvestigationForm";
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusChip } from "@/components/ui";

export default function InvestigationsPage() {
  const { data, error, loading, refresh } = useApi(() => api.investigations());

  return (
    <div>
      <PageHeader
        title="Investigations"
        description="Submit an incident and watch specialized agents collect evidence through AgntID-governed tools."
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <Panel title="New investigation" hint="read-only evidence collection">
          <InvestigationForm />
        </Panel>
        <Panel title="History" hint="persisted investigations" action={<button className="btn-ghost" onClick={() => void refresh()}>Refresh</button>}>
          {error && <ErrorState message={error} />}
          {loading && <LoadingState />}
          {!loading && !error && (data?.length ?? 0) === 0 && (
            <EmptyState title="No investigations yet" message="Your investigations will appear here after you submit an incident." />
          )}
          <div className="space-y-2">
            {data?.map((item) => (
              <Link
                key={item.investigation_id}
                href={`/investigations/${item.investigation_id}`}
                className="flex items-center justify-between gap-3 rounded-lg border border-slate-800/70 px-4 py-3 transition hover:border-cyan-500/40 hover:bg-cyan-500/5"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-200">{item.affected_service}</p>
                  <p className="mt-0.5 truncate text-xs text-slate-500">{item.incident_description}</p>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <StatusChip state={item.execution_status} />
                  <ArrowRight size={15} className="text-slate-600" />
                </div>
              </Link>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
