export type Role = "admin" | "operator" | "viewer";
export type Severity = "info" | "low" | "medium" | "high" | "critical";
export type IncidentStatus = "open" | "acknowledged" | "investigating" | "resolved";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
export interface Tokens {
  access_token: string;
  refresh_token: string;
  expires_in: number;
}
export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  is_active: boolean;
}
export interface Me {
  user: User;
  organization_id: string;
  organization_name: string;
  role: Role;
}

export interface ServerLatest {
  timestamp?: string;
  cpu?: number | null;
  memory?: number | null;
  disk?: number | null;
  net_sent?: number | null;
  net_recv?: number | null;
  load?: number | null;
  processes?: number | null;
  cores?: number | null;
  per_core?: number[] | null;
}
export interface Server {
  id: string;
  hostname: string;
  operating_system: string | null;
  kernel_version: string | null;
  architecture: string | null;
  status: string;
  is_simulated: boolean;
  importance: number;
  registered_at: string;
  last_seen: string | null;
  latest: ServerLatest;
  agent_version: string | null;
  active_incidents: number;
}
export interface MetricPoint {
  t: string;
  cpu: number | null;
  memory: number | null;
  disk: number | null;
  net_sent: number | null;
  net_recv: number | null;
  load: number | null;
  processes: number | null;
  anomaly_score?: number | null;
  anomaly?: boolean | null;
}
export interface Process {
  pid: number;
  parent_pid: number | null;
  process_name: string;
  cpu_usage: number | null;
  memory_usage: number | null;
  thread_count: number | null;
  status: string | null;
  running_seconds: number | null;
  timestamp: string;
}
export interface LogEntry {
  id: number;
  server_id: string;
  hostname: string | null;
  timestamp: string;
  severity: string;
  source: string;
  message: string;
  event_signature: string;
  occurrences: number;
}
export interface AffectedMetric {
  metric: string;
  deviation: number | null;
  rule?: string;
  value?: number;
}
export interface Incident {
  id: string;
  server_id: string | null;
  hostname: string | null;
  title: string;
  description: string;
  severity: Severity;
  status: IncidentStatus;
  anomaly_score: number | null;
  affected_metrics: AffectedMetric[];
  occurrence_count: number;
  detected_at: string;
  last_seen_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  resolution_notes: string | null;
  assigned_user_id: string | null;
  is_simulated: boolean;
}
export interface RootCause {
  cause: string;
  supporting_evidence: string[];
  contradictory_evidence: string[];
  confidence: "low" | "medium" | "high";
  verified: boolean;
}
export interface DiagnosisReport {
  incident_summary: string;
  observed_symptoms: string[];
  potential_root_causes: RootCause[];
  affected_services: string[];
  recommended_investigation_steps: string[];
  recommended_actions: string[];
  source_citations: string[];
  missing_information: string[];
  uncertainty: string;
  requires_human_review: boolean;
}
export interface EvidenceRef {
  id: string;
  kind: string;
  title: string;
  content: string;
}
export interface Diagnosis {
  id: string;
  summary: string;
  report: DiagnosisReport;
  evidence: EvidenceRef[];
  model_name: string;
  created_at: string;
  trace: { node: string; status: string; duration_ms: number; note: string; iteration: number }[];
}
export interface IncidentDetail extends Incident {
  evidence: { id: string; evidence_type: string; evidence_reference: string; timestamp: string; details: Record<string, unknown> }[];
  diagnoses: Diagnosis[];
  related: Incident[];
}
export interface TimelineEvent {
  id: string;
  kind: string;
  message: string;
  user_id: string | null;
  timestamp: string;
}
export interface KnowledgeDoc {
  id: string;
  title: string;
  source: string;
  document_type: string;
  mime_type: string;
  content_hash: string;
  version: number;
  processing_status: string;
  error: string | null;
  chunk_count: number;
  meta: Record<string, unknown>;
  uploaded_at: string;
}
export interface Chunk {
  id: string;
  ordinal: number;
  heading: string;
  page: number | null;
  text: string;
  token_count: number;
}
export interface SearchHit {
  chunk_id: string;
  document_id: string;
  title: string;
  heading: string;
  page: number | null;
  text: string;
  score: number;
  ranks: Record<string, number>;
  citation: string;
}
export interface AlertRule {
  id: string;
  name: string;
  metric: string;
  condition: string;
  threshold: number;
  duration_seconds: number;
  severity: Severity;
  enabled: boolean;
}
export interface ServiceNodeT {
  id: string;
  name: string;
  kind: string;
  importance: number;
  server_id: string | null;
  hostname: string | null;
  server_status: string | null;
  incidents: { id: string; severity: Severity; title: string }[];
  directly_affected: boolean;
  impacted: boolean;
  depends_on: string[];
  dependants: string[];
}
export interface ChatAnswer {
  answer: string;
  evidence: EvidenceRef[];
  tools_used: string[];
  model_name: string;
  insufficient_evidence: boolean;
  trace: Record<string, unknown>[];
}
