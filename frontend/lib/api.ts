"use client";

import type {
  AgentDescriptor,
  EvidenceItem,
  Health,
  IncidentReport,
  IntegrationStateName,
  IntegrationsStatus,
  InvestigationCreated,
  InvestigationDetail,
  InvestigationSummary,
  ProgressEvent,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";
const KEY_STORAGE = "sentinelops_api_key";

export function getApiKey(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(KEY_STORAGE) || process.env.NEXT_PUBLIC_API_KEY || "";
}

export function setApiKey(key: string): void {
  window.localStorage.setItem(KEY_STORAGE, key.trim());
}

export function apiBase(): string {
  return API_URL;
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const key = getApiKey();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(key ? { "X-API-Key": key } : {}),
    ...(init?.headers as Record<string, string> | undefined),
  };
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Backend is unreachable. Start the FastAPI service.");
  }
  const text = await response.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    throw new ApiError(response.status, "INVALID_RESPONSE", "Backend returned a non-JSON response.");
  }
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string } })?.error;
    throw new ApiError(response.status, error?.code || "HTTP_ERROR", error?.message || "Request failed.");
  }
  return body as T;
}

export const api = {
  health: () => request<Health>("/health"),
  integrations: () => request<IntegrationsStatus>("/api/v1/integrations/status"),
  agents: () => request<AgentDescriptor[]>("/api/v1/agents"),
  investigations: () => request<InvestigationSummary[]>("/api/v1/investigations"),
  investigation: (id: string) => request<InvestigationDetail>(`/api/v1/investigations/${id}`),
  evidence: (id: string) => request<EvidenceItem[]>(`/api/v1/investigations/${id}/evidence`),
  timeline: (id: string) =>
    request<Array<{ timestamp: string; title: string; description: string; source: string }>>(
      `/api/v1/investigations/${id}/timeline`,
    ),
  createInvestigation: (payload: {
    incident_description: string;
    affected_service: string;
    severity: "critical" | "high" | "medium" | "low";
    start_time?: string;
    end_time?: string;
  }) =>
    request<InvestigationCreated>("/api/v1/investigations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancel: (id: string) =>
    request<{ investigation_id: string; status: string }>(`/api/v1/investigations/${id}/cancel`, {
      method: "POST",
    }),
  approve: (id: string) =>
    request<{ executed: boolean; message: string }>(`/api/v1/remediations/${id}/approve`, {
      method: "POST",
    }),
};

export function streamUrl(id: string): string {
  const key = encodeURIComponent(getApiKey());
  return `${API_URL}/api/v1/investigations/${id}/stream?api_key=${key}`;
}

export function stateColor(state: IntegrationStateName | string): string {
  if (state === "connected") return "text-emerald-300 border-emerald-500/40 bg-emerald-500/10";
  if (state === "degraded") return "text-amber-300 border-amber-500/40 bg-amber-500/10";
  return "text-rose-300 border-rose-500/40 bg-rose-500/10";
}

export function confidenceColor(confidence: string): string {
  if (confidence === "High") return "text-emerald-300 border-emerald-500/40 bg-emerald-500/10";
  if (confidence === "Medium") return "text-cyan-300 border-cyan-500/40 bg-cyan-500/10";
  if (confidence === "Low") return "text-amber-300 border-amber-500/40 bg-amber-500/10";
  return "text-slate-400 border-slate-600 bg-slate-700/20";
}

export type { IncidentReport, ProgressEvent };
