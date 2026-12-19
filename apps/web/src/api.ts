// Typed client for the DevPulse API. In dev, Vite proxies /api to FastAPI.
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

export interface Trial {
  id: number;
  code: string;
  title: string;
  min_age: number;
  max_age: number;
  target_enrollment: number;
}

export interface TrialProgress {
  trial_id: number;
  enrolled: number;
  target: number;
  percent: number;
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

  listTrials: () => request<Trial[]>("/trials"),
  trialProgress: (id: number) => request<TrialProgress>(`/trials/${id}/progress`),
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
  ai: { enabled: boolean; text: string; model?: string; error?: string };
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
  } | null;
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

export interface Outcomes {
  adoption_date: string;
  window_days: number;
  assumptions: { engineers: number; hourly_rate_usd: number; hours_per_week: number };
  before: Period;
  after: Period;
  kpis: KpiRow[];
  benchmarks: Record<Tier, Record<string, string>>;
  contains_sample_data: boolean;
}

export interface ValueReport {
  tasks_completed: number;
  hours_saved: number;
  fte_equivalent: number;
  gross_value_usd: number;
  ai_cost_usd: number;
  net_value_usd: number;
  roi_multiple: number | null;
  categories: {
    category: string;
    tasks: number;
    hours_saved: number;
    value_usd: number;
    speedup: number | null;
  }[];
  contains_sample_data: boolean;
}

const qs = (params: Record<string, string | number | boolean | undefined>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};

export const ops = {
  summary: (windowS = 300) => request<OpsSummary>(`/ops/summary${qs({ window_s: windowS })}`),
  logs: (f: { window_s?: number; level?: string; route?: string; min_status?: number; q?: string; limit?: number }) =>
    request<{ count: number; logs: LogEntry[] }>(`/ops/logs${qs(f)}`),
  analyze: (windowS = 900, useAi = true) =>
    request<LogAnalysis>(`/ops/logs/analyze${qs({ window_s: windowS, use_ai: useAi })}`, {
      method: "POST",
    }),
  setChaos: (body: { enabled: boolean; latency_ms: number; error_rate: number }) =>
    request("/ops/chaos", { method: "POST", body: JSON.stringify(body) }),
  devops: () => request<DevOpsOverview>("/ops/devops"),
  dora: (days = 30) => request<Dora & { benchmarks: Outcomes["benchmarks"] }>(`/ops/dora${qs({ days })}`),
  outcomes: (a: { days?: number; engineers?: number; hourly_rate?: number }) =>
    request<Outcomes>(`/ops/outcomes${qs(a)}`),
  loadSample: (days = 90) =>
    Promise.all([
      request(`/ops/outcomes/sample${qs({ days })}`, { method: "POST" }),
      request(`/ops/value/sample`, { method: "POST" }),
    ]),
  clearSample: () =>
    Promise.all([
      request(`/ops/outcomes/sample`, { method: "DELETE" }),
      request(`/ops/value/sample`, { method: "DELETE" }),
    ]),
  value: (a: { days?: number; hourly_rate?: number }) =>
    request<ValueReport>(`/ops/value${qs(a)}`),
};
