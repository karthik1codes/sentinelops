export type IntegrationStateName = "connected" | "degraded" | "disconnected";

export interface IntegrationState {
  name: string;
  state: IntegrationStateName;
  transport: string;
  discovered: boolean;
  approved: boolean;
  invocation_confirmed: boolean;
  tools_discovered: string[];
  tools_approved: string[];
  tools_invocation_confirmed: string[];
  errors: string[];
  notes: string[];
  checked_at: string | null;
}

export interface IntegrationsStatus {
  agntid: IntegrationState;
  grafana: IntegrationState;
  github: IntegrationState;
  daytona: IntegrationState;
  capabilities: Record<string, IntegrationState>;
  generated_at: string;
}

export interface InvestigationSummary {
  investigation_id: string;
  title: string;
  incident_description: string;
  affected_service: string;
  severity: string;
  status: string;
  execution_status: string;
  confidence: string;
  current_agent: string | null;
  progress: number;
  created_at: string;
  updated_at: string;
}

export interface InvestigationCreated {
  investigation_id: string;
  status: string;
  stream_url: string;
  message: string;
}

export interface EvidenceItem {
  evidence_id: string;
  source: string;
  tool_name: string;
  timestamp: string;
  service: string;
  description: string;
  raw_reference: string;
  confidence: string;
  metadata: Record<string, unknown>;
}

export interface AgentFinding {
  agent_name: string;
  summary: string;
  observations: string[];
  supporting_evidence: string[];
  missing_data: string[];
  confidence: string;
  errors: string[];
  status: string;
}

export interface Hypothesis {
  hypothesis: string;
  explanation: string;
  supporting_evidence: string[];
  counter_evidence: string[];
  confidence: string;
}

export interface Recommendation {
  id: string;
  title: string;
  description: string;
  risk_level: string;
  expected_impact: string;
  prerequisites: string[];
  approval_required: boolean;
  auto_execute_allowed: boolean;
  rollback_plan: string[];
  validation_steps: string[];
  status: string;
}

export interface TimelineEvent {
  timestamp: string;
  title: string;
  description: string;
  source: string;
  evidence_id: string | null;
  severity: string;
}

export interface IncidentReport {
  incident_id: string;
  title: string;
  severity: string;
  summary: string;
  affected_services: string[];
  timeline: TimelineEvent[];
  metrics: AgentFinding | null;
  logs: AgentFinding | null;
  traces: AgentFinding | null;
  github_changes: AgentFinding | null;
  root_cause_hypotheses: Hypothesis[];
  confidence: string;
  remediation_plan: Recommendation[];
  evidence: EvidenceItem[];
  limitations: string[];
  created_at: string;
}

export interface InvestigationDetail extends InvestigationSummary {
  time_range: Record<string, string | null>;
  investigation_plan: { steps?: Array<{ agent: string; intent: string }> };
  tool_availability: Record<string, unknown>;
  findings: Record<string, AgentFinding>;
  errors: string[];
  report?: IncidentReport | null;
}

export interface AgentDescriptor {
  name: string;
  display_name: string;
  responsibility: string;
  status: "idle" | "running" | "completed" | "degraded" | "failed";
  current_task: string | null;
  last_execution: string | null;
  tools_available: string[];
  tool_allowlist: string[];
  findings: string | null;
  errors: string[];
  stopping_condition: string;
}

export interface ProgressEvent {
  investigation_id: string;
  sequence: number;
  event_type: string;
  agent: string | null;
  message: string;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface Health {
  status: string;
  app: string;
  version: string;
  environment: string;
  database: string;
  investigations: number;
  llm_configured: boolean;
  timestamp: string;
}
