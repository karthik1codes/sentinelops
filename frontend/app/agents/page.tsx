"use client";

import { Bot, CircleCheck, CircleSlash, CircleX, Clock3 } from "lucide-react";
import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import { ErrorState, LoadingState, PageHeader, Panel } from "@/components/ui";

function StatusIcon({ status }: { status: string }) {
  if (status === "completed") return <CircleCheck size={16} className="text-emerald-400" />;
  if (status === "degraded") return <CircleSlash size={16} className="text-amber-400" />;
  if (status === "failed") return <CircleX size={16} className="text-rose-400" />;
  return <Clock3 size={16} className="text-slate-500" />;
}

export default function AgentsPage() {
  const { data, error, loading } = useApi(() => api.agents());

  return (
    <div>
      <PageHeader title="AI agents" description="Seven specialized agents with explicit prompts, allowlists, stopping conditions and evidence rules." />
      {error && <ErrorState message={error} />}
      {loading ? <LoadingState /> : (
        <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
          {data?.map((agent) => (
            <Panel key={agent.name} title={agent.display_name} hint={agent.status}>
              <div className="flex items-start gap-3">
                <span className="rounded-lg border border-slate-700 bg-slate-800/60 p-2 text-cyan-300"><Bot size={18} /></span>
                <div className="min-w-0">
                  <p className="text-xs leading-relaxed text-slate-400">{agent.responsibility}</p>
                  <p className="mt-2 flex items-center gap-2 text-[11px] text-slate-500">
                    <StatusIcon status={agent.status} /> status: {agent.status}
                  </p>
                </div>
              </div>
              <div className="mt-4 space-y-2 text-[11px]">
                <div>
                  <p className="label">Tools available (discovered + approved)</p>
                  <p className="mt-1 text-slate-400">{agent.tools_available.join(", ") || "none confirmed"}</p>
                </div>
                <div>
                  <p className="label">Tool allowlist</p>
                  <p className="mt-1 break-words font-mono text-slate-500">{agent.tool_allowlist.join(", ") || "no external tools"}</p>
                </div>
                <div>
                  <p className="label">Stopping condition</p>
                  <p className="mt-1 text-slate-400">{agent.stopping_condition}</p>
                </div>
                <div>
                  <p className="label">Last execution</p>
                  <p className="mt-1 text-slate-500">{agent.last_execution || "never"}</p>
                </div>
                {agent.findings && <div className="rounded border border-slate-800 p-2 text-slate-400">{agent.findings}</div>}
                {agent.errors.length > 0 && <div className="rounded border border-rose-500/30 p-2 text-rose-300">{agent.errors[0]}</div>}
              </div>
            </Panel>
          ))}
        </div>
      )}
    </div>
  );
}
