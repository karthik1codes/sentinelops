"use client";

import { useApi } from "@/hooks/useApi";
import { api } from "@/lib/api";
import type { IntegrationState } from "@/lib/types";
import { ErrorState, LoadingState, PageHeader, Panel, StatusChip } from "@/components/ui";

function IntegrationCard({ item }: { item: IntegrationState }) {
  const flags = [
    ["Discovered", item.discovered],
    ["Approved", item.approved],
    ["Invocation confirmed", item.invocation_confirmed],
  ] as const;
  return (
    <Panel title={item.name} hint={item.transport}>
      <div className="flex items-center justify-between">
        <StatusChip state={item.state} />
        <span className="text-[11px] text-slate-600">{item.checked_at ? new Date(item.checked_at).toLocaleTimeString() : "never"}</span>
      </div>
      <div className="mt-4 space-y-2">
        {flags.map(([label, value]) => (
          <div key={label} className="flex items-center justify-between rounded border border-slate-800/70 px-3 py-2 text-xs">
            <span className="text-slate-400">{label}</span>
            <span className={value ? "text-emerald-300" : "text-slate-600"}>{value ? "yes" : "no"}</span>
          </div>
        ))}
      </div>
      {item.tools_discovered.length > 0 && (
        <div className="mt-3">
          <p className="label">Discovered tools</p>
          <p className="mt-1 break-words font-mono text-[10px] text-slate-500">{item.tools_discovered.join(", ")}</p>
        </div>
      )}
      {item.tools_invocation_confirmed.length > 0 && (
        <div className="mt-2">
          <p className="label text-emerald-300">Confirmed by execution</p>
          <p className="mt-1 break-words font-mono text-[10px] text-slate-400">{item.tools_invocation_confirmed.join(", ")}</p>
        </div>
      )}
      {item.errors.map((error, i) => (
        <p key={i} className="mt-2 rounded border border-rose-500/30 bg-rose-500/5 p-2 text-[10px] text-rose-300">{error}</p>
      ))}
      {item.notes.map((note, i) => (
        <p key={i} className="mt-1 text-[10px] leading-relaxed text-slate-500">• {note}</p>
      ))}
    </Panel>
  );
}

export default function IntegrationsPage() {
  const { data, error, loading } = useApi(() => api.integrations());
  return (
    <div>
      <PageHeader
        title="Integrations"
        description="AgntID is the only MCP gateway. A handshake or discovery is not presented as proof that any tool can execute."
      />
      {error && <ErrorState message={error} />}
      {loading ? <LoadingState /> : data && (
        <>
          <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-4">
            {[data.agntid, data.grafana, data.github, data.daytona].map((item) => (
              <IntegrationCard key={item.name} item={item} />
            ))}
          </div>
          <div className="mt-6">
            <h2 className="label mb-3">Capability matrix</h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {Object.values(data.capabilities).map((item) => (
                <IntegrationCard key={item.name} item={item} />
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
