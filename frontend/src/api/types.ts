/** Response shapes of the backend, taken from backend/API.md and recorded responses. */

export type Resource = 'cpu' | 'memory' | 'disk' | 'network';

export interface Stress {
  cpu: number;
  memory: number;
  disk: number;
  network: number;
  worst: number;
  worst_resource: Resource;
}

export interface Telemetry {
  timestamp: number;
  cpu_percent: number;
  cpu_count: number;
  memory_percent: number;
  memory_used_gb: number;
  swap_percent: number;
  disk_read_mbps: number;
  disk_write_mbps: number;
  network_packets_per_s: number;
  network_mbps: number;
  load_avg_1m: number;
  process_count: number;
}

export interface Health {
  status: string;
  database: string;
  auto_apply: boolean;
  fix_mode: FixMode;
  dataset_found: boolean;
  models_ready: boolean;
  machine: string;
}

export type FixMode = 'manual' | 'approve' | 'auto';

export interface Options {
  scenarios: string[];
  severities: string[];
  methods: { value: string; name: string }[];
  budget: { min: number; max: number; default: number };
  settings: { name: string; min: number; max: number; step: number }[];
  workload_kinds: string[];
  fix_modes: FixMode[];
  problem_threshold: number;
  workload_types: string[];
  resources: Resource[];
}

export interface Signal {
  metric: string;
  resource: string;
  name: string;
  value: number;
  unit: string;
  usual: number;
  deviation: number;
  direction: 'higher' | 'lower';
}

export interface Program {
  pid: number;
  name: string;
  cpu_percent: number;
  memory_percent: number;
}

export interface RootCause {
  resource: string;
  text: string;
  signals: Signal[];
  busiest_programs?: Program[];
  compared_with: string;
  note: string;
}

export interface DetectorResult {
  flag: boolean;
  score: number;
  threshold?: number;
}

export interface Diagnosis {
  problem: boolean;
  summary: string;
  alarm_raised_by: string[];
  alarming_seconds: string;
  workload_type: string;
  classifier_said?: Record<string, string>;
  confidence: number;
  probabilities: Record<string, number>;
  scenario: string | null;
  severity: string | null;
  not_detectable_here: string[];
  anomaly: Record<string, DetectorResult | string>;
  models: {
    classifier: string;
    alarm: string;
    compared: string[];
    classifier_cv_accuracy: number;
    classifier_cv_macro_f1: number;
    not_uploaded?: string[];
  };
  root_cause: RootCause | null;
  stress?: Stress;
  simulated: boolean;
}

export interface Incident {
  id: string;
  created_at: string;
  source: string;
  scenario: string | null;
  severity: string | null;
  telemetry?: Telemetry;
  diagnosis?: Record<string, unknown> & { stress?: Stress; user_text?: string; summary?: string; above_theta?: string[] };
  fixes?: Fix[];
}

export interface Fix {
  id: string;
  created_at: string;
  incident_id: string | null;
  container: string;
  scenario: string | null;
  severity: string | null;
  source: string;
  settings: Settings;
  status: 'applying' | 'kept' | 'rolled_back';
  stress_before: number;
  stress_after?: number | null;
  recovered?: boolean;
  recovery_time_s?: number | null;
  simulated: boolean;
}

export interface Overview {
  telemetry: Telemetry;
  stress: Stress;
  diagnosis: Diagnosis | null;
  open_incident: Incident | null;
  open_container_incidents: Incident[];
  recent_incidents: Incident[];
  recent_fixes: Fix[];
  fix_mode: FixMode;
  auto_apply: boolean;
  watching: boolean;
  docker_available: boolean;
  not_ready: Record<string, string>;
  simulated: boolean;
}

export interface HistoryPoint {
  timestamp: string;
  cpu_percent: number;
  memory_percent: number;
  swap_percent: number;
  disk_read_mbps: number;
  disk_write_mbps: number;
  network_rx_mbps: number;
  network_tx_mbps: number;
}

export interface Settings {
  cpu_cap: number;
  mem_cap: number;
  io_cap: number;
  net_cap: number;
  workers: number;
  priority: number;
}

export interface Recommendation {
  scenario: string;
  severity: string;
  method: string;
  p_cpu: number;
  p_memory: number;
  p_disk: number;
  p_network: number;
  pred_success: number;
  pred_mttr_s: number;
  pred_resource_cost: number;
  pred_collateral: number;
  pred_score: number;
  trials: number;
  settings: Settings;
  simulated: boolean;
}

export interface CheckedCandidate {
  source: string;
  name: string;
  passed: boolean;
  decision: string;
  reasons: string[];
  settings: Settings | null;
  predicted_success: number | null;
  simulated: boolean;
}

export interface CheckedPlan {
  scenario: string;
  severity: string;
  approved: boolean;
  settings: Settings | null;
  source: string;
  predicted_success: number | null;
  checked: CheckedCandidate[];
  message: string;
  simulated: boolean;
}

export interface Job<R = unknown> {
  id: string;
  created_at: string;
  kind: string;
  status: 'queued' | 'running' | 'done' | 'failed';
  params: Record<string, unknown>;
  result: R | null;
  error: string | null;
  progress?: { done: number; total: number; text: string };
  simulated: boolean;
}

export interface Predicted {
  success: number;
  mttr_s: number;
  resource_cost: number;
  collateral: number;
  latency: number;
  score: number;
  worst_stress_after: number;
}

export interface OptimiseResult {
  scenario: string;
  severity: string;
  method: string;
  method_name: string;
  budget: number;
  stress_before: Record<Resource, number>;
  best_settings: Settings;
  best_trial: number;
  predicted: Predicted;
  formula_predicted: Predicted;
  all_within_safe_range: boolean;
}

export interface Trial extends Settings {
  trial: number;
  score: number;
  recovered: number;
  crashed: number;
  recovery_time_s: number;
  worst_stress_after: number;
  resource_cost: number;
  collateral: number;
  within_safe_range: boolean;
}

export interface Watch {
  running: boolean;
  every_s: number;
  confirm_samples: number;
  last: { at: string; stress: Stress; above_theta: string[]; streak: number } | null;
  open_incident: Incident | null;
  detected_by: string;
  containers_note?: string;
  fix_mode: FixMode;
}

export interface FixStatus {
  auto_apply: boolean;
  fix_mode: FixMode;
  docker: { available: boolean; error?: string };
  theta: number;
  horizon_s: number;
  how_each_setting_is_applied: Record<string, string>;
}

export interface Workload {
  id?: string;
  container?: string;
  name?: string;
  kind?: string;
  intensity?: string;
  status?: string;
  [k: string]: unknown;
}

export interface Report {
  name: string;
  url: string;
}

/** POST /ask: nothing is changed by asking; each action is a button that calls one normal endpoint. */
export interface AskAction {
  /** ask: the console's own button to ask a question again */
  kind: 'start' | 'stop' | 'fix' | 'undo' | 'ask' | 'docker';
  label: string;
  method: 'POST' | 'DELETE';
  path: string;
  body: Record<string, unknown> | null;
}

/** One progress line: what is being done and, once known, what came out. */
export interface Step {
  n: number;
  text: string;
  result: string | null;
}

/** Groq, the online AI: it writes the answers on the Ask page. */
export interface OnlineStatus {
  active: boolean;
  model: string | null;
  note: string | null;
}

export interface AskAnswer {
  answer: string;
  /** fallback: our own answer, because Groq could not be reached. own: never left to an AI */
  answered_by: 'groq' | 'own' | 'fallback';
  language: string;
  facts: { label: string; value: string }[];
  actions: AskAction[];
  understood: { intent: string | null; confidence: number; resource: string | null; };
  steps: Step[];
  examples: string[];
  simulated: boolean;
}

export interface AskStatus {
  online: OnlineStatus;
  examples: string[];
}
