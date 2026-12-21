// Shared API fixtures + a URL-routed fetch mock for page tests.
// data/*.json are real API responses captured from the FastAPI app (12-month history loaded).
import agentStats from "./data/agent_stats.json";
import b2b from "./data/b2b.json";
import b2bDme from "./data/b2b_dme.json";
import b2c from "./data/b2c.json";
import compare from "./data/compare.json";
import delivery from "./data/delivery.json";
import evalDataset from "./data/eval_dataset.json";
import evalDatasets from "./data/eval_datasets.json";
import evalLeaderboard from "./data/eval_leaderboard.json";
import evalRun from "./data/eval_run.json";
import evalRuns from "./data/eval_runs.json";
import investment from "./data/investment.json";
import investmentDoctor from "./data/investment_doctor.json";
import evidence from "./data/evidence.json";
import meta from "./data/meta.json";
import releaseFlow from "./data/release_flow.json";
import codeFlow from "./data/code_flow.json";
import governance from "./data/governance.json";
import uptime from "./data/uptime.json";
import uptime90 from "./data/uptime_90d.json";
import observability from "./data/observability.json";
import trace from "./data/trace.json";
import tooling from "./data/tooling.json";
import audit from "./data/audit.json";
import auditTool from "./data/audit_tool.json";
import codeFlowDoctor from "./data/code_flow_doctor.json";
import missions from "./data/missions.json";
import overview from "./data/overview.json";
import providers from "./data/providers.json";
import providerListing from "./data/agent_providers.json";
import run from "./data/run.json";
import runs from "./data/runs.json";
import value12m from "./data/value_12m.json";
import value30d from "./data/value_30d.json";

export { uptime, uptime90, observability, trace, tooling, audit, auditTool, governance, codeFlow, codeFlowDoctor, evidence, releaseFlow, b2b, b2bDme, investment, investmentDoctor, evalDataset, evalDatasets, evalLeaderboard, evalRun, evalRuns, meta, providerListing, run, value12m, value30d };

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

const summary = {
  window_s: 300, requests: 10, rps: 0.03, error_rate: 0, p50_ms: 3, p95_ms: 8,
  slo: { availability_target: 0.995, p95_target_ms: 500, availability_ok: true, latency_ok: true, burn_rate: 0 },
  routes: [{ route: "/tasks", requests: 10, errors: 0, p50_ms: 3, p95_ms: 8 }],
  version: "0.1.0", environment: "test", uptime_s: 60,
  chaos: { enabled: false, latency_ms: 0, error_rate: 0 },
};

const routes: [RegExp, unknown][] = [
  [/\/ops\/value.*range=30d/, value30d],
  [/\/ops\/value/, value12m],
  [/\/ops\/delivery/, delivery],
  [/\/insights\/investment.*team=doctor/, investmentDoctor],
  [/\/insights\/investment/, investment],
  [/\/uptime.*range=90d/, uptime90],
  [/\/uptime/, uptime],
  [/\/observability\/traces\//, trace],
  [/\/observability/, observability],
  [/\/insights\/tooling/, tooling],
  [/\/governance\/audit.*kind=tool/, auditTool],
  [/\/governance\/audit/, audit],
  [/\/governance$/, governance],
  [/\/insights\/code-flow.*team=doctor/, codeFlowDoctor],
  [/\/insights\/code-flow/, codeFlow],
  [/\/release\/flow/, releaseFlow],
  [/\/release\/[\d.]+\/evidence$/, evidence],
  [/\/insights\/meta/, meta],
  [/\/insights\/overview/, overview],
  [/\/insights\/b2b.*segment=dme/, b2bDme],
  [/\/insights\/b2b/, b2b],
  [/\/insights\/b2c/, b2c],
  [/\/insights\/providers/, providers],
  [/\/evals\/datasets\/[\w-]+/, evalDataset],
  [/\/evals\/datasets/, evalDatasets],
  [/\/evals\/runs\/\d+/, evalRun],
  [/\/evals\/runs/, evalRuns],
  [/\/evals\/leaderboard/, evalLeaderboard],
  [/\/agents\/missions/, missions],
  [/\/agents\/providers/, providerListing],
  [/\/agents\/compare/, compare],
  [/\/agents\/runs\/\d+/, run],
  [/\/agents\/runs$/, runs],
  [/\/agents\/stats/, agentStats],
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

export function mockApi(overrides: [RegExp, unknown][] = []) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = String(input);
    if (init?.method === "POST" && /\/evals\/runs$/.test(url))
      return Promise.resolve(new Response(JSON.stringify({ runs: [evalRun.id] }), { status: 202 }));
    if (init?.method === "POST" && /\/agents\/runs$/.test(url))
      return Promise.resolve(new Response(JSON.stringify({ id: run.id, status: "queued" }), { status: 202 }));
    const body = [...overrides, ...routes].find(([re]) => re.test(url))![1];
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  });
}
