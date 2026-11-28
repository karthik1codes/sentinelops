"use client";

import { useState } from "react";
import { KeyRound, Save, Server } from "lucide-react";
import { api, apiBase, getApiKey, setApiKey } from "@/lib/api";
import { PageHeader, Panel } from "@/components/ui";

export default function SettingsPage() {
  const [key, setKey] = useState(() => (typeof window === "undefined" ? "" : getApiKey()));
  const [saved, setSaved] = useState(false);

  return (
    <div>
      <PageHeader title="Settings" description="Demo deployment configuration. Secrets are never written to source control." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="API authentication" hint="stored in this browser only">
          <div className="space-y-4">
            <div>
              <label className="label flex items-center gap-2" htmlFor="api-key"><KeyRound size={13} /> X-API-Key</label>
              <input
                id="api-key"
                type="password"
                className="input mt-2"
                placeholder="local-dev-key"
                value={key}
                onChange={(e) => { setKey(e.target.value); setSaved(false); }}
              />
              <p className="mt-1.5 text-[11px] text-slate-600">
                Demo role keys are defined by SENTINELOPS_API_KEYS in the backend environment.
              </p>
            </div>
            <button
              className="btn-primary"
              onClick={() => { setApiKey(key); setSaved(true); }}
            >
              <Save size={14} /> Save key
            </button>
            {saved && <p className="text-xs text-emerald-300">Saved locally. Reload any page to use it.</p>}
          </div>
        </Panel>

        <Panel title="Endpoints" hint="from environment">
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between gap-3 rounded border border-slate-800 px-3 py-2.5">
              <span className="flex items-center gap-2 text-slate-400"><Server size={14} /> Backend API</span>
              <code className="text-xs text-cyan-300">{apiBase()}</code>
            </div>
            <div className="flex items-center justify-between gap-3 rounded border border-slate-800 px-3 py-2.5">
              <span className="text-slate-400">AgntID MCP</span>
              <code className="text-xs text-slate-400">configured in backend .env</code>
            </div>
            <div className="flex items-center justify-between gap-3 rounded border border-slate-800 px-3 py-2.5">
              <span className="text-slate-400">Remediation execution</span>
              <code className="text-xs text-amber-300">disabled by design</code>
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}
