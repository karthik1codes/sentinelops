"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Play } from "lucide-react";
import { api, ApiError } from "@/lib/api";

export function InvestigationForm() {
  const router = useRouter();
  const [description, setDescription] = useState("");
  const [service, setService] = useState("");
  const [severity, setSeverity] = useState<"critical" | "high" | "medium" | "low">("high");
  const [window, setWindow] = useState("none");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const payload: {
        incident_description: string;
        affected_service: string;
        severity: "critical" | "high" | "medium" | "low";
        start_time?: string;
        end_time?: string;
      } = { incident_description: description, affected_service: service, severity };
      if (window === "1h") {
        payload.end_time = new Date().toISOString();
        payload.start_time = new Date(Date.now() - 3600_000).toISOString();
      } else if (window === "24h") {
        payload.end_time = new Date().toISOString();
        payload.start_time = new Date(Date.now() - 86_400_000).toISOString();
      }
      const created = await api.createInvestigation(payload);
      router.push(`/investigations/${created.investigation_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the investigation.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div>
        <label className="label" htmlFor="description">Incident description</label>
        <textarea
          id="description"
          className="input mt-2 min-h-[110px] resize-y"
          placeholder="e.g. Elevated 5xx error rate and p95 latency in the checkout API since 10:02 UTC, shortly after a deployment."
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          required
          minLength={10}
        />
        <p className="mt-1.5 text-[11px] text-slate-600">This text becomes the trusted user intent passed to AgntID.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label className="label" htmlFor="service">Affected service</label>
          <input id="service" className="input mt-2" placeholder="checkout-api" value={service} onChange={(e) => setService(e.target.value)} required />
        </div>
        <div>
          <label className="label" htmlFor="severity">Severity</label>
          <select id="severity" className="input mt-2" value={severity} onChange={(e) => setSeverity(e.target.value as typeof severity)}>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="window">Time range</label>
          <select id="window" className="input mt-2" value={window} onChange={(e) => setWindow(e.target.value)}>
            <option value="none">Tool defaults</option>
            <option value="1h">Last 1 hour</option>
            <option value="24h">Last 24 hours</option>
          </select>
        </div>
      </div>
      {error && <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">{error}</p>}
      <button className="btn-primary" type="submit" disabled={submitting || !description || !service}>
        {submitting ? <Loader2 className="animate-spin" size={15} /> : <Play size={15} />}
        {submitting ? "Starting…" : "Start investigation"}
      </button>
    </form>
  );
}
