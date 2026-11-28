"use client";

import { useParams } from "next/navigation";
import { useCallback, useState } from "react";
import { CheckCircle2, CircleSlash2, ShieldCheck, XCircle } from "lucide-react";
import { useApi } from "@/hooks/useApi";
import { useInvestigationStream } from "@/hooks/useInvestigationStream";
import { api, ApiError } from "@/lib/api";
import {
  ConfidenceChip, DataRow, EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusChip,
} from "@/components/ui";

const ACTIVE = new Set(["pending", "queued", "running", "validated"]);

export default function InvestigationDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const investigation = useApi(() => api.investigation(id), [id]);
  const evidence = useApi(() => api.evidence(id), [id]);
  const timeline = useApi(() => api.timeline(id), [id]);
  const { events, connected } = useInvestigationStream(id, ACTIVE.has(investigation.data?.execution_status || "pending"));
  const [approvals, setApprovals] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    await Promise.all([investigation.refresh(), evidence.refresh(), timeline.refresh()]);
  }, [investigation.refresh, evidence.refresh, timeline.refresh]);

  async function approve(recommendationId: string) {
    setBusy(recommendationId);
    try {
      const result = await api.approve(recommendationId);
      setApprovals((prev) => ({ ...prev, [recommendationId]: result.message }));
      await refreshAll();
    } catch (err) {
      setApprovals((prev) => ({ ...prev, [recommendationId]: err instanceof ApiError ? err.message : "Approval failed." }));
    } finally {
      setBusy(null);
    }
  }

  if (investigation.loading) return <LoadingState />;
  if (investigation.error) return <ErrorState message={investigation.error} />;
  const record = investigation.data;
  if (!record) return <EmptyState title="Investigation not found" message="This investigation does not exist." />;
  const report = record.report;

  return (
    <div>
      <PageHeader
        title={record.title}
        description={record.incident_description}
        action={
          <div className="flex items-center gap-3">
            <StatusChip state={record.execution_status} />
            <button className="btn-ghost" onClick={() => void refreshAll()}>Refresh</button>
          </div>
        }
      />

      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <div className="space-y-6">
          <Panel title="Investigation overview" hint={record.investigation_id}>
            <DataRow label="Affected service" value={record.affected_service} />
            <DataRow label="Severity" value={record.severity} />
            <DataRow label="Confidence" value={<ConfidenceChip value={record.confidence} />} />
            <DataRow label="Progress" value={`${Math.round(record.progress * 100)}%`} />
            <DataRow label="Time range" value={`${record.time_range?.start_time || "tool defaults"} → ${record.time_range?.end_time || "now"}`} />
            {record.errors.length > 0 && (
              <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
                {record.errors.map((e, i) => <p key={i}>{e}</p>)}
              </div>
            )}
          </Panel>

          {report && (
            <>
              <Panel title="Incident summary" hint="generated from confirmed evidence">
                <p className="text-sm leading-relaxed text-slate-300">{report.summary}</p>
                {report.limitations.length > 0 && (
                  <div className="mt-4 rounded-lg border border-amber-500/25 bg-amber-500/5 p-3">
                    <p className="label mb-2 text-amber-300">Limitations</p>
                    <ul className="space-y-1 text-xs text-amber-100/80">
                      {report.limitations.map((item, i) => <li key={i}>• {item}</li>)}
                    </ul>
                  </div>
                )}
              </Panel>

              <Panel title="Root cause hypotheses" hint="facts vs. hypotheses">
                {report.root_cause_hypotheses.length === 0 ? (
                  <EmptyState title="No hypotheses" message="Evidence was insufficient to rank a root cause." />
                ) : (
                  <div className="space-y-3">
                    {report.root_cause_hypotheses.map((h, i) => (
                      <div key={i} className="rounded-lg border border-slate-800 p-4">
                        <div className="flex items-center justify-between gap-3">
                          <p className="text-sm font-medium text-slate-100">{h.hypothesis}</p>
                          <ConfidenceChip value={h.confidence} />
                        </div>
                        <p className="mt-2 text-xs leading-relaxed text-slate-400">{h.explanation}</p>
                        <div className="mt-3 grid gap-3 sm:grid-cols-2">
                          <div className="rounded border border-emerald-500/20 bg-emerald-500/5 p-2.5">
                            <p className="label text-emerald-300">Supporting</p>
                            <p className="mt-1 text-[11px] text-slate-400">{h.supporting_evidence.join(", ") || "none"}</p>
                          </div>
                          <div className="rounded border border-amber-500/20 bg-amber-500/5 p-2.5">
                            <p className="label text-amber-300">Counter-evidence</p>
                            <p className="mt-1 text-[11px] text-slate-400">{h.counter_evidence.join(", ") || "none"}</p>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Panel>

              <Panel title="Remediation plan" hint="recommendations only — nothing is executed">
                {report.remediation_plan.length === 0 ? (
                  <EmptyState title="No recommendations" message="No safe recommendation could be derived from the evidence." />
                ) : (
                  <div className="space-y-3">
                    {report.remediation_plan.map((rec) => (
                      <div key={rec.id || rec.title} className="rounded-lg border border-slate-800 p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-medium text-slate-100">{rec.title}</p>
                          <span className={`chip ${rec.risk_level === "high" ? "border-rose-500/40 bg-rose-500/10 text-rose-300" : "border-amber-500/40 bg-amber-500/10 text-amber-300"}`}>
                            risk: {rec.risk_level}
                          </span>
                        </div>
                        <p className="mt-2 text-xs leading-relaxed text-slate-400">{rec.description}</p>
                        {rec.validation_steps.length > 0 && (
                          <p className="mt-2 text-[11px] text-slate-500">Validate: {rec.validation_steps.join("; ")}</p>
                        )}
                        <div className="mt-3 flex flex-wrap items-center gap-3">
                          <button
                            className="btn-ghost"
                            disabled={busy === rec.id || rec.status === "approved"}
                            onClick={() => void approve(rec.id)}
                          >
                            <ShieldCheck size={14} /> {rec.status === "approved" ? "Approved" : "Approve (no execution)"}
                          </button>
                          {approvals[rec.id] && <span className="max-w-lg text-[11px] text-amber-200/80">{approvals[rec.id]}</span>}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Panel>
            </>
          )}
        </div>

        <div className="space-y-6">
          <Panel title="Live execution" hint={connected ? "stream connected" : "stream idle / completed"}>
            {events.length === 0 ? (
              <EmptyState title="No live events" message="Events appear while an investigation is running. Historical events remain in the timeline." />
            ) : (
              <div className="max-h-96 space-y-2 overflow-y-auto font-mono text-[11px]">
                {events.map((event) => (
                  <div key={event.sequence} className="flex gap-2 border-b border-slate-800/50 pb-1.5">
                    <span className="w-24 shrink-0 text-slate-600">{event.agent || event.event_type}</span>
                    <span className={event.event_type === "error" ? "text-rose-300" : event.event_type === "warning" ? "text-amber-300" : "text-slate-300"}>
                      {event.message}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title="Timeline" hint="from evidence timestamps">
            {timeline.loading ? <LoadingState /> : timeline.data?.length ? (
              <div className="space-y-3">
                {timeline.data.map((event, i) => (
                  <div key={i} className="flex gap-3">
                    <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-cyan-400" />
                    <div>
                      <p className="text-xs font-medium text-slate-200">{event.title}</p>
                      <p className="text-[11px] text-slate-500">{event.source} · {event.timestamp}</p>
                    </div>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No timeline events" message="No evidence timestamps were returned by confirmed tools." />}
          </Panel>

          <Panel title="Evidence" hint={`${evidence.data?.length || 0} items`}>
            {evidence.error ? <ErrorState message={evidence.error} /> : evidence.data?.length ? (
              <div className="max-h-96 space-y-2 overflow-y-auto">
                {evidence.data.map((item) => (
                  <div key={item.evidence_id} className="rounded-lg border border-slate-800 p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-mono text-cyan-300">{item.tool_name}</span>
                      <span className="text-[10px] text-slate-600">{item.timestamp}</span>
                    </div>
                    <p className="mt-1.5 text-xs text-slate-300">{item.description}</p>
                    <p className="mt-1 truncate font-mono text-[10px] text-slate-600">{item.raw_reference}</p>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No evidence" message="No tool invocation succeeded, so no evidence was recorded." />}
          </Panel>

          <Panel title="Agent findings" hint="per-specialist status">
            {Object.keys(record.findings).length === 0 ? (
              <EmptyState title="No findings yet" message="Agent findings are stored as they complete." />
            ) : (
              <div className="space-y-2">
                {Object.entries(record.findings).map(([name, finding]) => (
                  <div key={name} className="rounded-lg border border-slate-800 p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-slate-200">{name}</span>
                      {finding.status === "completed" ? <CheckCircle2 size={14} className="text-emerald-400" /> : <CircleSlash2 size={14} className="text-amber-400" />}
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">{finding.summary}</p>
                    {finding.errors?.length > 0 && <p className="mt-1 text-[10px] text-rose-300/80">{finding.errors[0]}</p>}
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title="Agents" hint="last execution">
            {report?.metrics || report?.logs || report?.traces || report?.github_changes ? (
              <div className="space-y-2">
                {([
                  ["Metrics", report.metrics],
                  ["Logs", report.logs],
                  ["Traces", report.traces],
                  ["GitHub", report.github_changes],
                ] as Array<[string, import("@/lib/types").AgentFinding | null]>).map(([label, finding]) => (
                  <div key={String(label)} className="flex items-center justify-between gap-2 rounded border border-slate-800 px-3 py-2 text-xs">
                    <span className="text-slate-300">{label}</span>
                    <span className="text-slate-500">{finding ? (finding as { status: string }).status : "not run"} · {(finding as { confidence?: string })?.confidence || "—"}</span>
                  </div>
                ))}
              </div>
            ) : <EmptyState title="No specialist results" message="Results appear when the investigation completes." />}
          </Panel>

          {report && (
            <Panel title="Cancel" hint="stop a running investigation">
              <button
                className="btn-ghost text-rose-300"
                disabled={!ACTIVE.has(record.execution_status)}
                onClick={async () => { await api.cancel(id); await refreshAll(); }}
              >
                <XCircle size={14} /> Cancel investigation
              </button>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
