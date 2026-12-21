import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SoftwareFactoryPage } from "../pages/SoftwareFactoryPage";

const config = {
  jira: { ready: true, detail: "https://cirventis.atlassian.net · project HVM" },
  github: { ready: true, detail: "cirventis/helixvm" },
  git: { ready: true, detail: "origin → github.com/cirventis/helixvm.git · PRs target main" },
  can_start: true,
  settings: { max_review_rounds: 2, max_ci_fixes: 1 },
  stages: ["intake", "requirements", "approval", "architecture", "reproduce", "development", "testing", "review", "pr", "ci", "jira"],
  agents: [
    { id: "requirements", name: "Requirements agent", role: "Requirements agent: specs", tools: [], model: "claude-sonnet-5-5" },
    { id: "coder", name: "Coding agent", role: "Coding agent: code", tools: ["write_file"], model: "claude-sonnet-5-5" },
  ],
};
const story = {
  key: "HVM-12",
  summary: "Reschedule an appointment",
  type: "Story",
  status: "To Do",
  labels: [],
  description: "Acceptance: POST /telehealth/appointments/{id}/reschedule",
  url: "https://cirventis.atlassian.net/browse/HVM-12",
};
const base = {
  id: 3,
  agent_run_id: 9,
  issue_key: "HVM-12",
  issue_summary: "Reschedule an appointment",
  issue_url: story.url,
  stage: "approval",
  status: "awaiting_approval",
  push: true,
  provider: "anthropic",
  model_plan: "mix",
  model_name: "Recommended mix",
  branch: "",
  pr_url: "",
  pr_number: null,
  ci_status: "",
  review_rounds: 0,
  ci_fixes: 0,
  approved_by: "",
  approved_at: null,
  error: "",
  created_at: "2026-12-21T10:00:00Z",
  finished_at: null,
  current_step: "Waiting for spec sign-off",
  cost_usd: 0.0312,
  tokens: 5400,
  llm_calls: 1,
  tool_calls: 1,
};
const detail = {
  ...base,
  stages: config.stages,
  agents: [{ id: "requirements", name: "Requirements agent", role: "", tools: [], model: "claude-sonnet-5-5", llm_calls: 1, tool_calls: 1, tokens: 5400, cost_usd: 0.0312, ms: 4000 }],
  artifacts: {
    story,
    stages: { intake: { status: "done", duration_ms: 400 }, requirements: { status: "done", duration_ms: 9000, note: "3 scenarios" }, approval: { status: "running" } },
    spec: {
      user_story: "As a care coordinator I can move an appointment",
      scenarios: [
        { id: "AC-1", title: "Move to a free slot", given: "a scheduled visit", when: "rescheduled", then: "200 with the new time" },
        { id: "AC-2", title: "Cancelled visit", given: "a cancelled visit", when: "rescheduled", then: "409" },
      ],
      out_of_scope: ["Patient notifications"],
      open_questions: [],
      risk: "medium",
      risk_reason: "Double booking affects patients",
    },
  },
};

function mockFetch(calls: { url: string; init?: RequestInit }[]) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const body = url.includes("/factory/config")
      ? config
      : url.includes("/factory/stories")
        ? { ready: true, detail: "", default_key: "HVM-12", allow_write: false, stories: [{ ...story, key: "HVM-3", summary: "Other" }, story] }
        : url.endsWith("/factory/runs")
          ? [base]
          : url.includes("/approve")
            ? { id: 3 }
            : url.includes("/factory/runs/3")
              ? detail
              : url.includes("/agents/providers")
                ? { default: "anthropic", providers: [{ id: "anthropic", name: "Anthropic API", available: true, hint: "", default_model: "claude-haiku-5-5", models: [{ id: "mix", name: "Recommended mix" }, { id: "claude-haiku-5-5", name: "Claude Haiku 5.5" }] }] }
                : {};
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
}

afterEach(() => vi.restoreAllMocks());

describe("SoftwareFactoryPage", () => {
  it("shows readiness, the Jira story, the spec and the sign-off", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", mockFetch(calls));
    render(<SoftwareFactoryPage />);
    expect((await screen.findAllByText(/cirventis\/helixvm/)).length).toBe(2);
    expect(await screen.findByRole("option", { name: /HVM-12 · Reschedule an appointment/ })).toBeInTheDocument();
    expect(await screen.findByText("Move to a free slot")).toBeInTheDocument();
    // JIRA_ISSUE_KEY preselects the story; read-only Jira is stated.
    expect((screen.getByLabelText("Jira story") as HTMLSelectElement).value).toBe("HVM-12");
    expect(screen.getByText(/Jira is read-only/)).toBeInTheDocument();
    expect(screen.getByText("risk medium")).toBeInTheDocument();
    const stages = screen.getByRole("list", { name: "Factory stages" });
    expect(within(stages).getByText("Spec sign-off")).toBeInTheDocument();
    // The sign-off step says it is waiting for the person, with a live clock and a link down.
    expect(within(stages).getByText(/waiting for you · /)).toBeInTheDocument();
    expect(within(stages).getByText(/Review and approve/)).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/Waiting for you/);

    const approve = screen.getByRole("button", { name: "Approve spec and build" });
    expect(approve).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Signed off by"), "Santi, VP Engineering");
    await userEvent.click(approve);
    await waitFor(() => expect(calls.some((c) => c.url.includes("/factory/runs/3/approve"))).toBe(true));
    const sent = calls.find((c) => c.url.includes("/approve"))!;
    expect(JSON.parse(String(sent.init!.body))).toEqual({ approver: "Santi, VP Engineering" });
  });

  it("never shows sample, test or demo data wording", async () => {
    vi.stubGlobal("fetch", mockFetch([]));
    render(<SoftwareFactoryPage />);
    await screen.findByText("Move to a free slot");
    expect(document.body.textContent).not.toMatch(/sample data|test data|demo data|proof of concept|\bPoC\b/i);
  });
});
