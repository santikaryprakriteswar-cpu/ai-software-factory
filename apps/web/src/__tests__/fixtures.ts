// Shared API fixtures + a URL-routed fetch mock for page tests.

const dora = {
  deployments: 40, deployment_frequency_per_week: 9, lead_time_hours: 20,
  change_fail_rate: 0.09, deployment_rework_rate: 0.05, recovery_time_hours: 4, incidents: 3,
  tiers: { deployment_frequency: "elite", lead_time: "elite", change_fail_rate: "high", recovery_time: "high" },
  overall_tier: "high",
};

const benchmarks = {
  elite: { lead_time: "< 1 day", deploy_freq: "on demand", change_fail_rate: "5%", recovery: "< 1 hour" },
  high: { lead_time: "1 day – 1 week", deploy_freq: "daily – weekly", change_fail_rate: "20%", recovery: "< 1 day" },
  medium: { lead_time: "1 week – 1 month", deploy_freq: "weekly – monthly", change_fail_rate: "10%", recovery: "< 1 day" },
  low: { lead_time: "1 – 6 months", deploy_freq: "monthly+", change_fail_rate: "40%", recovery: "1 week – 1 month" },
};

export const outcomes = {
  adoption_date: "2026-09-19T00:00:00",
  window_days: 90,
  assumptions: { engineers: 8, hourly_rate_usd: 110, hours_per_week: 40 },
  before: { ...dora, overall_tier: "medium" },
  after: dora,
  kpis: [
    { kpi: "onboarding_cycle_days", label: "Customer onboarding time", unit: "days",
      before: 20.4, after: 11.3, change: -0.45, improved: true, headline: "45% faster" },
    { kpi: "features_per_week", label: "Features delivered / week", unit: "per week",
      before: 9.3, after: 16.3, change: 0.75, improved: true, headline: "1.8× higher" },
    { kpi: "cost_per_item_usd", label: "Engineering cost per delivered item", unit: "USD",
      before: 2514, after: 1304, change: -0.48, improved: true, headline: "48% lower" },
    { kpi: "bug_turnaround_hours", label: "Bug turnaround", unit: "hours",
      before: 70.6, after: 31.2, change: -0.56, improved: true, headline: "56% faster" },
  ],
  benchmarks,
  contains_sample_data: true,
};

export const value = {
  tasks_completed: 140, hours_saved: 210.5, fte_equivalent: 1.32, gross_value_usd: 23155,
  ai_cost_usd: 280, net_value_usd: 22875, roi_multiple: 82.7, contains_sample_data: true,
  categories: [{ category: "Code review", tasks: 40, hours_saved: 20, value_usd: 2200, speedup: 3 }],
};

const summary = {
  window_s: 300, requests: 10, rps: 0.03, error_rate: 0, p50_ms: 3, p95_ms: 8,
  slo: { availability_target: 0.995, p95_target_ms: 500, availability_ok: true, latency_ok: true, burn_rate: 0 },
  routes: [{ route: "/tasks", requests: 10, errors: 0, p50_ms: 3, p95_ms: 8 }],
  version: "0.1.0", environment: "test", uptime_s: 60,
  chaos: { enabled: false, latency_ms: 0, error_rate: 0 },
};

const routes: [RegExp, unknown][] = [
  [/\/ops\/outcomes/, outcomes],
  [/\/ops\/value/, value],
  [/\/ops\/dora/, { ...dora, days: 30, benchmarks }],
  [/\/ops\/devops/, { configured: false, message: "Set GITHUB_TOKEN", runs: [], metrics: null }],
  [/\/ops\/summary/, summary],
  [/\/ops\/logs\/analyze/, {
    findings: [{ severity: "high", title: "6× HTTP 503 on /tasks", evidence: "injected fault" }],
    error_clusters: [], slow_routes: [],
    hypothesis: "Errors carry the chaos-drill marker", summary,
    ai: { enabled: false, text: "Set ANTHROPIC_API_KEY" },
  }],
  [/\/ops\/logs/, { count: 0, logs: [] }],
  [/./, []],
];

export function mockApi() {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = String(input);
    const body = routes.find(([re]) => re.test(url))![1];
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  });
}
