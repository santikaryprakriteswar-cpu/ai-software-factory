// Typed client for the EngineeringPulse API. In dev, Vite proxies /api to FastAPI.
const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export type TaskStatus = "todo" | "in_progress" | "in_review" | "done";
export type TaskPriority = "low" | "medium" | "high" | "critical";

export interface Task {
  id: number;
  title: string;
  description: string;
  status: TaskStatus;
  priority: TaskPriority;
  assignee: string | null;
  jira_key: string | null;
  created_at: string;
}

export interface Provider {
  id: number;
  name: string;
  specialty: string;
}

export interface Appointment {
  id: number;
  provider_id: number;
  patient_id: number;
  start_time: string;
  end_time: string;
  status: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const api = {
  listTasks: (status?: TaskStatus) =>
    request<Task[]>(`/tasks${status ? `?status=${status}` : ""}`),
  createTask: (body: Pick<Task, "title"> & Partial<Task>) =>
    request<Task>("/tasks", { method: "POST", body: JSON.stringify(body) }),
  updateTask: (id: number, body: Partial<Task>) =>
    request<Task>(`/tasks/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  listProviders: () => request<Provider[]>("/telehealth/providers"),
  listAppointments: () => request<Appointment[]>("/telehealth/appointments"),
};

// ---------------- Ops / DevOps / Business value ----------------
export type Tier = "elite" | "high" | "medium" | "low";

export interface RouteStat {
  route: string;
  requests: number;
  errors: number;
  p50_ms: number;
  p95_ms: number;
}

export interface OpsSummary {
  window_s: number;
  requests: number;
  rps: number;
  error_rate: number;
  p50_ms: number;
  p95_ms: number;
  slo: {
    availability_target: number;
    p95_target_ms: number;
    availability_ok: boolean;
    latency_ok: boolean;
    burn_rate: number;
  };
  routes: RouteStat[];
  version: string;
  environment: string;
  uptime_s: number;
  chaos: { enabled: boolean; latency_ms: number; error_rate: number };
}

export interface LogEntry {
  time: string;
  level: "info" | "warn" | "error";
  method: string;
  route: string;
  status: number;
  ms: number;
  request_id: string;
  detail: string;
}

export interface Finding {
  severity: "high" | "medium" | "low";
  title: string;
  evidence: string;
}

export interface LogAnalysis {
  findings: Finding[];
  error_clusters: { route: string; status: number; detail: string; count: number }[];
  slow_routes: { route: string; p95_ms: number; requests: number }[];
  hypothesis: string;
  summary: OpsSummary;
  ai: { enabled: boolean; text: string; model?: string; provider?: string; error?: string };
}

export interface PipelineRun {
  id: number;
  workflow: string;
  branch: string;
  event: string;
  status: string;
  conclusion: string | null;
  actor: string;
  commit: string;
  started_at: string;
  url: string;
}

export interface DevOpsOverview {
  configured: boolean;
  message?: string;
  error?: string;
  repository?: string;
  runs: PipelineRun[];
  metrics: {
    runs: number;
    success_rate: number | null;
    median_duration_min: number | null;
    deploy_workflow_runs?: number;
    deploy_workflow_success_rate?: number | null;
  } | null;
  dora?: LiveDora | null;
}

export interface LiveDeploy {
  run_id: number;
  sha: string;
  message: string;
  deployed_at: string;
  url: string;
  pr: { number: number; title: string; url: string } | null;
  first_commit_at: string | null;
  lead_time_hours: number | null;
  failed: boolean;
  failed_because: string;
  remediation: boolean;
}

export interface LiveIncident {
  number: number;
  title: string;
  opened_at: string;
  closed_at: string | null;
  hours: number | null;
  url: string;
}

export interface LiveDora extends Dora {
  days: number;
  branch: string;
  workflow: string;
  incident_label: string;
  open_incidents: number;
  deploys: LiveDeploy[];
  incident_list: LiveIncident[];
  api_calls: number;
  as_of: string;
}

export interface Dora {
  deployments: number;
  deployment_frequency_per_week: number;
  lead_time_hours: number | null;
  change_fail_rate: number | null;
  deployment_rework_rate: number | null;
  recovery_time_hours: number | null;
  incidents: number;
  tiers: Record<string, Tier | null>;
  overall_tier: Tier | null;
}

export interface KpiRow {
  kpi: string;
  label: string;
  unit: string;
  before: number | null;
  after: number | null;
  change: number | null;
  improved: boolean | null;
  headline: string | null;
}

export type Period = Dora & {
  from: string;
  to: string;
  items_delivered: number;
  throughput_per_week: number;
  features_per_week: number;
  onboarding_cycle_days: number | null;
  feature_lead_days: number | null;
  bug_turnaround_hours: number | null;
  cost_per_item_usd: number | null;
  ai_assisted_share: number | null;
};

export interface DeliveryMonth {
  month: string;
  label: string;
  in_range: boolean;
  deployment_frequency_per_week: number;
  lead_time_hours: number | null;
  change_fail_rate: number | null;
  recovery_time_hours: number | null;
  throughput_per_week: number;
  bug_turnaround_hours: number | null;
  feature_lead_days: number | null;
  onboarding_cycle_days: number | null;
  ai_assisted_share: number | null;
  cost_per_item_usd: number | null;
  overall_tier: Tier | null;
}

export interface Delivery {
  range: { key: string; from: string; to: string };
  team: string | null;
  baseline: Period;
  current: Period;
  kpis: KpiRow[];
  months: DeliveryMonth[];
  benchmarks: Record<Tier, Record<string, string>>;
}

export interface Milestone {
  month: string;
  kind: "measure" | "dip" | "training" | "launch";
  title: string;
  detail: string;
  training_hours?: number;
}

export interface ValueMonth {
  month: string;
  label: string;
  runs: number;
  active_engineers: number;
  adoption: number;
  hours_saved: number;
  gross_value: number;
  business_uplift: number;
  ai_spend: number;
  training_cost: number;
  net_value: number;
  cumulative_net: number;
  in_range: boolean;
  partial: boolean;
}

export interface ValueRow {
  name: string;
  runs: number;
  hours_saved: number;
  value_usd: number;
}

export interface ValueReport {
  range: { key: string; from: string };
  lens: "engineering" | "business";
  milestones: Milestone[];
  engineers: number;
  hourly_rate_usd: number;
  months: ValueMonth[];
  payback_month: string | null;
  payback_months: number | null;
  trough: { month: string; cumulative_net: number } | null;
  totals: {
    runs: number;
    hours_saved: number;
    hours_per_engineer_week: number;
    fte_equivalent: number;
    gross_value_usd: number;
    business_uplift_usd: number;
    ai_spend_usd: number;
    training_cost_usd: number;
    net_value_usd: number;
    ai_investment_usd: number;
    cost_per_engineer_month_usd: number;
    engineering_cost_usd: number;
    net_value_pct_of_engineering_cost: number;
    roi_multiple: number | null;
    adoption_latest: number;
    run_rate_net_annual_usd: number;
    run_rate_month: string | null;
    run_rate_roi: number | null;
  };
  categories: ValueRow[];
  teams: ValueRow[];
}

// ---------------- Business insights ----------------
export type KpiUnit = "count" | "usd" | "pct" | "hours" | "minutes" | "days" | "rating" | "number";

export interface Kpi {
  id: string;
  label: string;
  unit: KpiUnit;
  value: number;
  baseline: number;
  change: number | null;
  better: "up" | "down";
  improved: boolean | null;
  spark: number[];
  hint: string;
}

export interface Option {
  id: string;
  name: string;
}

export interface Meta {
  organization: {
    company: string;
    b2c_brand: string;
    environment: string;
    cloud_region: string;
    headquarters: string;
    states_covered: number;
  };
  measurement: { from: string; to: string; months: number };
  ranges: Option[];
  default_range: string;
  regions: Option[];
  segments: Option[];
  visit_types: Option[];
  payers: Option[];
  conditions: Option[];
  channels: Option[];
  teams: Option[];
  milestones: Milestone[];
}

export interface Stage {
  stage: string;
  baseline: number;
  current: number;
}

export interface TrendPoint {
  period: string;
  label: string;
  days: number;
  [k: string]: number | string;
}

export interface RangeInfo {
  key: string;
  from: string;
  to: string;
}

export interface B2B {
  range: RangeInfo;
  partners_live: number;
  new_partners: number;
  kpis: Kpi[];
  trend: TrendPoint[];
  funnel: Stage[];
  segments: {
    id: string;
    name: string;
    partners: number;
    orders_per_month: number;
    first_pass: number;
    turnaround_h: number;
    onboarding_days: number;
    revenue: number;
  }[];
  regions: { id: string; name: string; orders_per_month: number }[];
}

export interface MixRow {
  id: string;
  name: string;
  visits_per_month: number;
  ttt_min: number;
}

export interface B2C {
  range: RangeInfo;
  kpis: Kpi[];
  trend: TrendPoint[];
  funnel: Stage[];
  conditions: MixRow[];
  channels: MixRow[];
  visit_types: MixRow[];
  payers: MixRow[];
}

export interface Providers {
  range: RangeInfo;
  physicians: number;
  states_covered: number | null;
  kpis: Kpi[];
  trend: TrendPoint[];
}

export interface Overview {
  range: RangeInfo;
  business: Kpi[];
  delivery: { kpis: KpiRow[]; tier_before: Tier | null; tier_now: Tier | null };
  ai: {
    totals: ValueReport["totals"];
    payback_month: string | null;
    trough: ValueReport["trough"];
    months: ValueMonth[];
  };
  milestones: Milestone[];
  partners_live: number;
  physicians: number;
}

export type Params = Record<string, string | number | boolean | undefined | null>;

const qs = (params: Params) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params))
    if (v !== undefined && v !== null && v !== "" && v !== "all") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};

export const ops = {
  summary: (windowS = 300) => request<OpsSummary>(`/ops/summary${qs({ window_s: windowS })}`),
  logs: (f: { window_s?: number; level?: string; route?: string; min_status?: number; q?: string; limit?: number }) =>
    request<{ count: number; logs: LogEntry[] }>(`/ops/logs${qs(f)}`),
  analyze: (windowS = 900, useAi = true, provider?: string, model?: string) =>
    request<LogAnalysis>(
      `/ops/logs/analyze${qs({ window_s: windowS, use_ai: useAi, provider, model })}`,
      { method: "POST" },
    ),
  setChaos: (body: { enabled: boolean; latency_ms: number; error_rate: number }) =>
    request("/ops/chaos", { method: "POST", body: JSON.stringify(body) }),
  devops: (p: { days?: number; fresh?: boolean } = {}) =>
    request<DevOpsOverview>(`/ops/devops${qs(p as Params)}`),
  delivery: (p: Params) => request<Delivery>(`/ops/delivery${qs(p)}`),
  value: (p: Params) =>
    request<ValueReport>(`/ops/value${qs(p)}`),
};

// ---------------------------------------------------------------- investment mix (sustaining vs new)
export type InvestmentType = "new" | "sustaining";

export interface InvestmentCard extends Dora {
  name: string;
  items: number;
  items_per_week: number;
  cycle_days: number | null;
  hours: number;
  capacity_share: number | null;
  cost_usd: number;
  cost_per_month_usd: number;
  cost_per_item_usd: number | null;
  hours_per_item: number | null;
  ai_assisted_share: number | null;
  by_kind: Record<string, number>;
}

export interface InvestmentCompareRow {
  kpi: string;
  label: string;
  unit: string;
  before: number | null;
  after: number | null;
  change: number | null;
  improved: boolean | null;
}

export interface PIObjectiveRow {
  team: string;
  title: string;
  investment: InvestmentType;
  committed: boolean;
  planned_bv: number;
  actual_bv: number | null;
  depends_on: string;
  dependency_status: "" | "on_time" | "late" | "missed";
}

export interface ProgramIncrement {
  id: string;
  from: string;
  to: string;
  status: "done" | "current";
  objectives: number;
  committed: number;
  stretch: number;
  accepted: number;
  stretch_accepted: number;
  planned_bv: number;
  actual_bv: number;
  actual_bv_stretch: number;
  predictability: number | null;
  objectives_met: number;
  dependencies: number;
  dependencies_on_time: number;
  dependencies_late: number;
  dependencies_missed: number;
  sustaining_objectives: number;
  sustaining_capacity_share: number | null;
  new_capacity_share: number | null;
  deploys: number;
  new_change_fail_rate: number | null;
  sustaining_change_fail_rate: number | null;
  objective_list: PIObjectiveRow[];
}

export interface InvestmentMonth {
  month: string;
  label: string;
  in_range: boolean;
  [key: string]: string | number | boolean | null;
}

export interface Investment {
  range: { key: string; from: string; to: string };
  team: string | null;
  types: { id: InvestmentType; name: string; kinds: string[] }[];
  target_sustaining_capacity: number | null;
  baseline: Record<InvestmentType, InvestmentCard>;
  current: Record<InvestmentType, InvestmentCard>;
  compare: Record<InvestmentType, InvestmentCompareRow[]>;
  freed: {
    hours: number;
    usd: number;
    engineer_weeks_per_month: number;
    new_hours: number;
    new_usd: number;
    new_share_before: number | null;
    new_share_after: number | null;
  };
  months: InvestmentMonth[];
  pis: ProgramIncrement[];
  pi_target: [number, number];
}

export const insights = {
  meta: () => request<Meta>("/insights/meta"),
  overview: (p: Params) => request<Overview>(`/insights/overview${qs(p)}`),
  b2b: (p: Params) => request<B2B>(`/insights/b2b${qs(p)}`),
  b2c: (p: Params) => request<B2C>(`/insights/b2c${qs(p)}`),
  providers: (p: Params) => request<Providers>(`/insights/providers${qs(p)}`),
  investment: (p: Params) => request<Investment>(`/insights/investment${qs(p)}`),
  codeFlow: (p: Params) => request<CodeFlow>(`/insights/code-flow${qs(p)}`),
};

// ---------------- Agent factory (LangGraph + MCP) ----------------
export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "timed_out" | "cancelled";
export type SpanKind = "node" | "llm" | "tool" | "message" | "eval";

export interface AgentInfo {
  id: string;
  role: string;
  model: string;
  tools: string[];
}

export interface Mission {
  id: string;
  title: string;
  area: string;
  goal: string;
  agents: string[];
  rubric: string[];
  tags: string[];
}

export type ProviderId = "anthropic" | "bedrock" | "openai" | "ollama";

export interface ModelChoice {
  id: string; // "mix" or one model id for every agent
  name: string;
  model?: string; // provider-specific id, e.g. us.anthropic.claude-haiku-5-5
  vendor?: string; // who made the model: Anthropic, Meta, Amazon, OpenAI, ...
}

export interface OllamaSuggestion {
  id: string;
  name: string;
  note: string;
  installed: boolean;
  pull: string;
}

export interface ProviderInfo {
  id: ProviderId;
  name: string;
  available: boolean;
  hint: string;
  region?: string;
  credentials?: string;
  verified?: boolean;
  base_url?: string;
  suggested?: OllamaSuggestion[];
  models: ModelChoice[];
  default_model: string;
}

export interface ProviderListing {
  default: ProviderId;
  providers: ProviderInfo[];
}

export interface CompareRow {
  provider: string;
  provider_name: string;
  model_plan: string;
  model_name: string;
  runs: number;
  goal_met_rate: number;
  avg_duration_s: number | null;
  avg_tokens: number | null;
  avg_cost_usd: number | null;
  avg_eval_score: number | null;
  avg_iterations: number | null;
  missions: number;
  succeeded: number;
  avg_llm_latency_ms: number | null;
  cost_per_goal_met_usd: number | null;
  tool_calls: number;
  tool_success_rate: number | null;
  latest_run: number;
}

export interface MissionCatalog extends ProviderListing {
  settings: { max_iterations: number; eval_threshold: number; max_tool_steps: number };
  agents: AgentInfo[];
  missions: Mission[];
}

export interface AgentRun {
  id: number;
  mission: string;
  title: string;
  goal: string;
  status: RunStatus;
  provider: string;
  model_plan: string;
  model_name: string;
  iterations: number;
  eval_score: number | null;
  goal_met: boolean;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  llm_calls: number;
  tool_calls: number;
  result: string;
  error: string;
  current_step: string; // live "now: ..." line while the run is in progress
  started_at: string;
  finished_at: string | null;
  duration_s: number | null;
}

export interface AgentSpan {
  seq: number;
  iteration: number;
  kind: SpanKind;
  agent: string;
  target: string;
  name: string;
  status: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  started_ms: number;
  duration_ms: number;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  content: any;
}

export interface AgentRunDetail extends AgentRun {
  spans: AgentSpan[];
  models: string[];
  edges: { from: string; to: string; count: number }[];
}

export interface AgentStats {
  runs: number;
  finished: number;
  goal_met: number;
  success_rate: number | null;
  avg_eval_score: number | null;
  avg_iterations: number | null;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  avg_cost_usd: number | null;
  by_model: { model: string; calls: number; tokens_in: number; tokens_out: number; cost_usd: number }[];
  by_agent: { agent: string; llm_calls: number; tool_calls: number; tokens: number; cost_usd: number }[];
  tools: { tool: string; calls: number }[];
}

export const agents = {
  missions: () => request<MissionCatalog>("/agents/missions"),
  runs: () => request<AgentRun[]>("/agents/runs"),
  run: (id: number) => request<AgentRunDetail>(`/agents/runs/${id}`),
  start: (mission: string, provider: ProviderId, model: string) =>
    request<{ id: number; status: RunStatus }>("/agents/runs", {
      method: "POST",
      body: JSON.stringify({ mission, provider, model }),
    }),
  providers: (refresh = false) => request<ProviderListing>(`/agents/providers${qs({ refresh })}`),
  compare: (mission?: string) =>
    request<{ mission: string | null; rows: CompareRow[] }>(`/agents/compare${qs({ mission })}`),
  stats: () => request<AgentStats>("/agents/stats"),
  cancel: (id: number) => request<{ id: number; status: string }>(`/agents/runs/${id}/cancel`, { method: "POST" }),
  benchmark: (mission: string, targets: { provider: ProviderId; model: string }[]) =>
    request<{
      queued: { id: number; provider: ProviderId; model: string }[];
      skipped: { provider: string; model: string | null; reason: string }[];
    }>("/agents/benchmark", { method: "POST", body: JSON.stringify({ mission, targets }) }),
};

// ---------------------------------------------------------------- evaluation (golden datasets)
export interface EvalField {
  name: string;
  type: "binary" | "choice" | "multilabel";
  labels: string[] | "per_case";
  positive?: string | null;
  primary?: boolean;
  help?: string;
  scored_when?: Record<string, string> | null;
}

export interface EvalDatasetSummary {
  id: string;
  title: string;
  agent: string;
  description: string;
  version: string;
  hash: string;
  file: string;
  cases: number;
  task: EvalField["type"];
  positive: string | null;
  fields: EvalField[];
}

export interface EvalGoldenCase {
  id: string;
  ref: string;
  title: string;
  input: string;
  expected: Record<string, string | string[]>;
  rationale: string;
  options?: Record<string, string[]> | null;
}

export interface EvalDataset extends Omit<EvalDatasetSummary, "cases"> {
  instructions: string;
  cases: EvalGoldenCase[];
}

export interface EvalMetrics {
  primary_field?: string;
  positive?: string | null;
  unit?: string;
  tp?: number;
  fp?: number;
  fn?: number;
  tn?: number;
  precision?: number | null;
  recall?: number | null;
  f1?: number | null;
  specificity?: number | null;
  accuracy?: number | null;
  kappa?: number | null;
  cases?: number;
  cases_correct?: number;
  case_accuracy?: number | null;
  errors?: number;
  avg_latency_ms?: number | null;
  secondary?: Record<string, { scored: number; correct: number; accuracy: number | null; help: string }>;
}

export interface EvalRunInfo {
  id: number;
  dataset: string;
  dataset_version: string;
  provider: ProviderId;
  provider_name: string;
  model_plan: string;
  model_name: string;
  model: string;
  status: "queued" | "running" | "succeeded" | "failed";
  cases_total: number;
  cases_done: number;
  metrics: EvalMetrics;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  error: string;
  started_at: string;
  finished_at: string | null;
}

export interface EvalFieldScore {
  type: EvalField["type"];
  expected: string | string[] | null;
  got: string | string[] | null;
  outcome?: "TP" | "FP" | "FN" | "TN";
  correct: boolean | null;
  scored?: boolean;
  why: string;
  tp?: string[];
  fp?: string[];
  fn?: string[];
}

export interface EvalCaseTrace {
  case_id: string;
  status: "ok" | "error";
  correct: boolean;
  prompt: { role: string; content: string }[];
  answer: Record<string, unknown>;
  raw: string;
  expected: Record<string, string | string[]>;
  scoring: { fields: Record<string, EvalFieldScore>; correct: boolean };
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  error: string;
}

export interface EvalRunDetail extends EvalRunInfo {
  cases: EvalCaseTrace[];
}

export interface LeaderRow {
  run_id: number;
  dataset: string;
  dataset_version: string;
  provider: ProviderId;
  provider_name: string;
  model_plan: string;
  model_name: string;
  model: string;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  specificity: number | null;
  accuracy: number | null;
  kappa: number | null;
  case_accuracy: number | null;
  errors: number | null;
  avg_latency_ms: number | null;
  cost_usd: number;
}

export const evals = {
  datasets: () => request<{ datasets: EvalDatasetSummary[] }>("/evals/datasets"),
  dataset: (id: string) => request<EvalDataset>(`/evals/datasets/${id}`),
  start: (dataset: string, provider: ProviderId, model: string) =>
    request<{ runs: number[] }>("/evals/runs", { method: "POST", body: JSON.stringify({ dataset, provider, model }) }),
  runs: (dataset?: string) => request<EvalRunInfo[]>(`/evals/runs${qs({ dataset })}`),
  run: (id: number) => request<EvalRunDetail>(`/evals/runs/${id}`),
  leaderboard: () => request<{ rows: LeaderRow[] }>("/evals/leaderboard"),
};

// ---------------------------------------------------------------- release flow + validation evidence
export interface KanbanFlow {
  items: number;
  throughput_per_week: number;
  cycle_p50_days: number | null;
  cycle_p85_days: number | null;
  cycle_p95_days: number | null;
  sle_percentile: number;
  sle_days: number | null;
  wip: number | null;
  by_kind: Record<string, number>;
  weeks: { week: string; label: string; done: number; arrived: number }[];
}

export interface ReleaseGate { name: string; status: "passed" | "pending"; attempts: number }
export interface ReleaseStage { id: string; name: string; status: "passed" | "pending"; hours: number | null; gates: ReleaseGate[] }

export interface TrainRelease {
  version: string;
  train: string;
  pi: string;
  status: "released" | "validating" | "building";
  cut_date: string;
  release_date: string;
  pi_end: string;
  within_pi: boolean;
  days_cut_to_release: number;
  ip_stabilization_days: number;
  objectives_accepted: number;
  stretch_accepted: number;
  objectives_committed: number;
  predictability: number | null;
  dependencies_open: number;
  escaped_defects: number | null;
  first_pass_gate_rate: number;
  lead_hours_build_to_prod: number;
  evidence_automated_share: number;
  validation_doc_hours: number;
  validation_doc_hours_manual: number;
  stages: ReleaseStage[];
}

export interface Readiness {
  release: string;
  release_date: string;
  score: number;
  decision: "ready" | "on track" | "blocked";
  items: { check: string; value: string; status: "ok" | "warn" | "blocked" }[];
}

export interface ReleaseFlow {
  range: { key: string; from: string; to: string };
  team: string | null;
  kanban: KanbanFlow;
  kanban_baseline: KanbanFlow;
  train: string;
  stages: { id: string; name: string }[];
  releases: TrainRelease[];
  readiness: Readiness | null;
}

export interface EvidenceRow {
  requirement: string;
  title: string;
  team: string;
  investment: "new" | "sustaining";
  gxp_impact: "high" | "medium";
  stories: string[];
  pull_requests: { id: string; author: string; reviewer: string; ai_review: boolean }[];
  tests: { unit: number; oq: number; pq: number; passed: boolean; first_run_failures: number };
  approval: { by: string; meaning: string; at: string; e_signature: boolean } | null;
  trace: "complete" | "in progress" | "gap";
  assembled_by: "pipeline" | "manual";
}

export interface EvidencePack {
  release: string;
  train: string;
  pi: string;
  status: string;
  generated_at: string;
  summary: {
    requirements: number;
    traced_complete: number;
    trace_coverage: number | null;
    stories: number;
    pull_requests: number;
    reviewed_share: number | null;
    tests_executed: number;
    high_impact_requirements: number;
    approvals_signed: number;
    deviations: number;
    deviations_open: number;
    assembled_by_pipeline: number | null;
    doc_hours: number;
    doc_hours_manual: number;
  };
  matrix: EvidenceRow[];
  deviations: { id: string; requirement: string; summary: string; resolution: string; status: string }[];
}

export const release = {
  flow: (p: Params) => request<ReleaseFlow>(`/release/flow${qs(p)}`),
  evidence: (version: string) => request<EvidencePack>(`/release/${encodeURIComponent(version)}/evidence`),
  evidenceUrl: (version: string) => `${BASE}/release/${encodeURIComponent(version)}/evidence.md`,
};

// ---------------------------------------------------------------- code flow (PRs, AI vs stability)
export type StageId = "coding" | "pickup" | "review" | "deploy";

export interface FlowSummary {
  prs: number;
  per_week: number;
  per_engineer_week: number;
  ai_share: number | null;
  median_lines: number | null;
  over_budget_share: number | null;
  cycle_hours: number | null;
  pickup_hours: number | null;
  pickup_p75_hours: number | null;
  review_hours: number | null;
  deploy_hours: number | null;
  coding_hours: number | null;
  split: { stage: StageId; name: string; detail: string; share: number; hours: number | null }[];
  fail_rate: number | null;
  rework_rate: number | null;
}

export interface FlowChange {
  label: string;
  unit: "count" | "hours" | "pct" | "lines";
  before: number | null;
  after: number | null;
  good: "up" | "down";
  area: "speed" | "risk";
  better: boolean | null;
}

export interface FlowPeriod {
  dora: {
    deployments: number;
    deployment_frequency_per_week: number;
    lead_time_hours: number | null;
    change_fail_rate: number | null;
  };
  flow: FlowSummary;
  ai: FlowSummary;
  human: FlowSummary;
}

export interface FlowMonth {
  month: string;
  label: string;
  in_range: boolean;
  ai_share: number | null;
  change_fail_rate: number | null;
  lead_time_hours: number | null;
  deploys_per_week: number;
  rework_rate: number | null;
  median_lines: number | null;
  pickup_hours: number | null;
  cycle_hours: number | null;
  ai_median_lines: number | null;
  human_median_lines: number | null;
  ai_rework_rate: number | null;
  human_rework_rate: number | null;
}

export interface FlowPR {
  number: number;
  team: string;
  author: string;
  jira_key: string;
  ai_assisted: boolean;
  lines: number;
  files: number;
  coding_hours: number | null;
  pickup_hours: number | null;
  review_hours: number | null;
  deploy_hours: number | null;
  cycle_hours: number | null;
  deployed_at: string | null;
  caused_failure: boolean;
  reworked: boolean;
}

export interface CodeFlow {
  range: { key: string; from: string; to: string };
  team: string | null;
  budget_lines: number;
  rework_days: number;
  stages: { id: StageId; name: string; detail: string }[];
  verdict: { faster: boolean; breaking_more: boolean; headline: string; changes: FlowChange[] };
  peak: { month: string; label: string; change_fail_rate: number } | null;
  baseline: FlowPeriod;
  current: FlowPeriod;
  months: FlowMonth[];
  buckets: {
    bucket: string;
    range: string;
    prs: number;
    share: number | null;
    fail_rate: number | null;
    rework_rate: number | null;
    pickup_hours: number | null;
    ai_share: number | null;
  }[];
  guardrails: { month: string; title: string }[];
  recent: FlowPR[];
}

// ---------------------------------------------------------------- AI governance
export type ControlStatus = "pass" | "attention" | "declared";
export type AuditKind = "agent" | "tool" | "eval" | "system";

export interface GovModel {
  provider: ProviderId;
  provider_name: string;
  model: string;
  runtime_id?: string;
  name: string;
  vendor: string;
  status: "approved" | "pilot" | "blocked";
  owner: string;
  data_allowed: string;
  reviewed: string | null;
  review_due: string | null;
  review_overdue: boolean;
  eval_datasets: number;
  eval_total: number;
  eval_mean_f1: number | null;
  last_eval: string | null;
  agent_runs: number;
  goal_met: number;
  cost_usd: number;
}

export interface Governance {
  checked_at: string;
  review_cycle_days: number;
  models: GovModel[];
  mix_runs: number;
  agents: {
    id: string;
    role: string;
    owner: string;
    autonomy: string;
    tools: string[];
    writes: string[];
    default_model: string;
    missions: number;
    tool_calls: number;
    llm_calls: number;
  }[];
  tools: { server: string; tool: string; effect: "read" | "execute" | "write"; scope: string; agents: string[]; owner: string }[];
  skills: { skill: string; category: string; owner: string; manual_min: number; assisted_min: number }[];
  controls: { id: string; control: string; status: ControlStatus; evidence: string; where: string }[];
  summary: {
    agents: number;
    models: number;
    approved_models: number;
    tools: number;
    write_tools: number;
    skills: number;
    controls_pass: number;
    controls: number;
  };
}

export interface AuditEntry {
  at: string | null;
  kind: AuditKind;
  actor: string;
  action: string;
  target: string;
  detail: string;
  status: string;
  ref: string;
}

export const governance = {
  overview: () => request<Governance>("/governance"),
  audit: (kind?: string) => request<{ kind: string | null; events: AuditEntry[] }>(`/governance/audit${qs({ kind })}`),
};

// ---------------------------------------------------------------- uptime, observability, AI tooling
export interface UptimeService {
  service: string;
  team: string;
  customer_facing: boolean;
  slo: number;
  availability: number;
  meets_slo: boolean;
  impact_minutes: number;
  budget_minutes: number;
  budget_used: number | null;
  incidents: number;
  by_severity: Record<string, number>;
  mttr_hours: number | null;
  mttd_minutes: number | null;
  mtbf_days: number | null;
}

export interface Probe {
  name: string;
  url: string;
  up: boolean;
  status_code: number | null;
  latency_ms: number;
  error: string;
  checked_at: string;
}

export interface Uptime {
  range: { key: string; from: string; to: string };
  slo: number;
  slo_internal: number;
  source: string;
  availability: number | null;
  services: UptimeService[];
  months: {
    month: string;
    label: string;
    in_range: boolean;
    availability: number | null;
    services_meeting_slo: number;
    incidents: number;
    mttd_minutes: number | null;
    by_service: Record<string, number>;
  }[];
  probes: Probe[];
  recent: {
    id: number;
    title: string;
    service: string;
    severity: string;
    opened_at: string;
    resolved_at: string | null;
    hours_open: number;
    impact_minutes: number;
    deploy: string | null;
  }[];
}

export interface TraceSummary {
  trace_id: string;
  name: string;
  kind: "http" | "agent";
  start: string;
  duration_ms: number;
  spans: number;
  db_spans: number;
  llm_spans: number;
  tool_spans: number;
  status: "ok" | "error";
  http_status: number | null;
}

export interface TraceDetail {
  trace_id: string;
  duration_ms: number;
  spans: {
    span_id: string;
    parent_id: string | null;
    name: string;
    depth: number;
    offset_ms: number;
    duration_ms: number;
    status: string;
    attributes: Record<string, unknown>;
  }[];
}

export interface Observability {
  otel: { enabled: boolean; service_name: string; exporter: string | null; azure_monitor: boolean; buffered_spans: number };
  stack: { name: string; role: string; url: string | null; up: boolean; detail: string }[];
  signals: {
    window_s: number;
    requests: number;
    rps: number;
    error_rate: number;
    p50_ms: number | null;
    p95_ms: number | null;
    routes: { route: string; requests: number; errors: number; p50_ms: number; p95_ms: number }[];
  };
  traces: TraceSummary[];
  coverage: {
    service: string;
    logs: boolean;
    metrics: boolean;
    traces: boolean;
    slo: boolean;
    alerts: boolean;
    runbook: boolean;
    verified: boolean;
    score: number;
  }[];
  months: { month: string; label: string; mttd_minutes: number | null; incidents: number; traces_cover: number | null; slo_cover: number | null }[];
  mttd_before: number | null;
  mttd_now: number | null;
  grafana_url: string;
  jaeger_url: string;
}

export interface ToolingTool {
  id: string;
  name: string;
  vendor: string;
  category: string;
  status: "standard" | "pilot" | "evaluating" | "retired";
  why: string;
  retired?: string | null;
  share_now: number | null;
  share_jan: number | null;
  cost_month_now: number | null;
  cost_range: number;
  hours_saved: number | null;
  cost_per_hour_saved: number | null;
  measured_runs: number;
  measured_cost_usd: number;
}

export interface Tooling {
  range: { key: string; from: string; to: string };
  engineers: number;
  tools: ToolingTool[];
  months: (Record<string, number | string | boolean | null> & { month: string; label: string; in_range: boolean; total_cost: number })[];
  principles: string[];
  totals: {
    cost_month_now: number;
    cost_month_jan: number;
    cost_range: number;
    cost_per_engineer_month: number;
    hours_saved: number;
    value_per_dollar: number | null;
  };
}

export const platform = {
  uptime: (p: Params) => request<Uptime>(`/uptime${qs(p)}`),
  observability: () => request<Observability>("/observability"),
  trace: (id: string) => request<TraceDetail>(`/observability/traces/${id}`),
  tooling: (p: Params) => request<Tooling>(`/insights/tooling${qs(p)}`),
};

// ---------------------------------------------------------------- software factory (Jira -> PR)
export interface FactoryReady {
  ready: boolean;
  detail: string;
}
export interface FactoryAgent {
  id: string;
  name: string;
  role: string;
  tools: string[];
  model: string;
}
export interface FactoryConfig {
  jira: FactoryReady;
  github: FactoryReady;
  git: FactoryReady;
  can_start: boolean;
  settings: Record<string, number | boolean | string[]>;
  stages: string[];
  agents: FactoryAgent[];
}
export interface JiraStory {
  key: string;
  summary: string;
  type: string;
  status: string;
  labels: string[];
  description: string;
  url: string;
}
export type FactoryStatus = "queued" | "running" | "awaiting_approval" | "succeeded" | "failed" | "cancelled" | "rejected";
export interface FactoryRun {
  id: number;
  agent_run_id: number;
  issue_key: string;
  issue_summary: string;
  issue_url: string;
  stage: string;
  status: FactoryStatus;
  push: boolean;
  provider: string;
  model_plan: string;
  model_name: string;
  branch: string;
  pr_url: string;
  pr_number: number | null;
  ci_status: string;
  review_rounds: number;
  ci_fixes: number;
  approved_by: string;
  approved_at: string | null;
  error: string;
  created_at: string;
  finished_at: string | null;
  current_step: string;
  cost_usd: number;
  tokens: number;
  llm_calls: number;
  tool_calls: number;
}
export interface Scenario {
  id: string;
  title: string;
  given: string;
  when: string;
  then: string;
}
export interface FactorySpec {
  user_story: string;
  scenarios: Scenario[];
  out_of_scope: string[];
  open_questions: string[];
  risk: "low" | "medium" | "high";
  risk_reason: string;
}
export interface FactoryDesign {
  summary: string;
  files: { path: string; change: string }[];
  api_contract: string;
  data_changes: string;
  test_plan: { scenario_id: string; test_name: string; file: string }[];
  risks: string[];
}
export interface FactoryTests {
  exit_code: number;
  tests?: number;
  passed?: number;
  failed?: number;
  errors?: number;
  skipped?: number;
  failing?: string[];
  summary: string;
}
export interface FactoryLint {
  ok: boolean;
  ruff: string;
  format: string;
  mypy: string;
}
export interface FactoryRound {
  round: number;
  dev_report: string;
  tests: FactoryTests;
  lint: FactoryLint;
  traceability: { scenario: string; title: string; tests: string[] }[];
  review?: { verdict: "approve" | "request_changes"; summary: string; findings: { severity: string; file: string; comment: string }[] };
  gate?: { ok: boolean; reasons: string[] };
}
export interface FactoryStage {
  status: "running" | "done" | "skipped" | "failed";
  note?: string;
  duration_ms?: number;
  started_at?: string;
}
export interface FactoryCheck {
  id: number;
  name: string;
  status: string;
  conclusion: string | null;
  url: string;
}
export interface FactoryArtifacts {
  story?: JiraStory;
  spec?: FactorySpec;
  spec_history?: { spec: FactorySpec; notes: string }[];
  design?: FactoryDesign;
  rounds?: FactoryRound[];
  files?: string[];
  pr?: { title: string; body: string; commit: string; draft: boolean; pushed: boolean; url?: string; number?: number };
  ci?: { checks?: FactoryCheck[]; state?: string; failures?: { checks: string[]; log: string }[]; fixes?: { report: string; commit: string }[] };
  jira?: { comment: string; moved_to: string | null; read_only?: boolean };
  reproduce?: { reproduced: boolean; failing_before_fix: string[]; tests: FactoryTests; commit: string };
  stages?: Record<string, FactoryStage>;
}
export interface FactoryRunDetail extends FactoryRun {
  artifacts: FactoryArtifacts;
  agents: (FactoryAgent & { llm_calls: number; tool_calls: number; tokens: number; cost_usd: number; ms: number })[];
  stages: string[];
}

export const factory = {
  config: (push = true) => request<FactoryConfig>(`/factory/config${qs({ push })}`),
  stories: () =>
    request<{ ready: boolean; detail: string; default_key: string; allow_write: boolean; stories: JiraStory[] }>("/factory/stories"),
  runs: () => request<FactoryRun[]>("/factory/runs"),
  run: (id: number) => request<FactoryRunDetail>(`/factory/runs/${id}`),
  start: (issue_key: string, provider: ProviderId, model: string, push: boolean) =>
    request<{ id: number }>("/factory/runs", {
      method: "POST",
      body: JSON.stringify({ issue_key, provider, model, push }),
    }),
  approve: (id: number, approver: string) =>
    request<{ id: number }>(`/factory/runs/${id}/approve`, { method: "POST", body: JSON.stringify({ approver }) }),
  revise: (id: number, notes: string) =>
    request<{ id: number }>(`/factory/runs/${id}/revise`, { method: "POST", body: JSON.stringify({ notes }) }),
  reject: (id: number, notes: string) =>
    request<{ id: number }>(`/factory/runs/${id}/reject`, { method: "POST", body: JSON.stringify({ notes }) }),
  cancel: (id: number) => request<{ id: number }>(`/factory/runs/${id}/cancel`, { method: "POST" }),
  patchUrl: (id: number) => `${BASE}/factory/runs/${id}/patch`,
  patch: async (id: number) => (await fetch(`${BASE}/factory/runs/${id}/patch`)).text(),
};
