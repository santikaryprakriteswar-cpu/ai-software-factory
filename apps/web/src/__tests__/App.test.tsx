import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { mockApi, providerListing, run, value12m, value30d } from "./fixtures";

const money = (n: number) => Math.round(n).toLocaleString("en-US");

describe("App navigation", () => {
  beforeEach(() => {
    window.location.hash = "";
    mockApi();
  });
  afterEach(() => vi.restoreAllMocks());

  it("opens on Business Value and switches between all screens", async () => {
    render(<App />);
    expect(
      screen.getByRole("heading", { name: "Business value of AI-assisted engineering" }),
    ).toBeInTheDocument();

    const screens: [string, RegExp][] = [
      ["Executive Overview", /Executive overview/],
      ["Investment Mix", /Investment mix: sustaining vs new/],
      ["Marketplace (B2B)", /Cirventis Marketplace \(B2B\)/],
      ["HelixVM (B2C)", /HelixVM \(B2C\)/],
      ["Provider Network", /Provider network/],
      ["Agent Trace", /Agent trace/],
      ["Evaluation", /Evaluation: golden datasets/],
      ["Delivery (DORA)", /Delivery performance/],
      ["Release Flow", /Release flow: Kanban/],
      ["Reliability (SRE)", /Reliability \(SRE\)/],
      ["Log Analyzer", /Log analyzer/],
      ["Engineering Backlog", /Engineering backlog/],
    ];
    for (const [tab, heading] of screens) {
      await userEvent.click(screen.getByRole("tab", { name: tab }));
      expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    }
    expect(screen.queryByRole("tab", { name: /Trials/ })).not.toBeInTheDocument();
  });

  it("never shows sample, test or demo wording", async () => {
    render(<App />);
    await screen.findByTestId("net-value");
    expect(document.body.textContent).not.toMatch(/sample data|test data|demo data|proof of concept|\bPoC\b/i);
  });
});

describe("Filters drive the numbers", () => {
  beforeEach(() => {
    window.location.hash = "";
    mockApi();
  });
  afterEach(() => vi.restoreAllMocks());

  it("Business Value: J-curve and net value follow the time range", async () => {
    render(<App />);
    expect(
      await screen.findByRole("img", { name: /J-curve: cumulative net value/ }),
    ).toBeInTheDocument();
    const before = (await screen.findByTestId("net-value")).textContent;
    expect(before).toContain(money(value12m.totals.net_value_usd));

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Time range" }), "30d");
    await waitFor(() => expect(screen.getByTestId("net-value").textContent).not.toBe(before));
    expect(screen.getByTestId("net-value").textContent).toContain(money(value30d.totals.net_value_usd));
  });

  it("Marketplace: choosing a partner segment changes the KPIs", async () => {
    window.location.hash = "#/b2b";
    render(<App />);
    await screen.findByRole("heading", { name: /Cirventis Marketplace/ });
    const tile = async () => (await screen.findAllByTestId("kpi-orders"))[0].textContent;
    const before = await tile();
    await userEvent.selectOptions(
      await screen.findByRole("combobox", { name: "Partner segment" }),
      "dme",
    );
    await waitFor(async () => expect(await tile()).not.toBe(before));
  });
});

describe("Agent trace", () => {
  beforeEach(() => {
    window.location.hash = "#/agents";
    mockApi();
  });
  afterEach(() => vi.restoreAllMocks());

  it("shows the reason → act → eval loop, MCP calls, tokens and cost", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Agent trace/ })).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Agent communication graph" })).toBeInTheDocument();
    expect(screen.getByText(/reason again ×1/)).toBeInTheDocument();
    const loop = screen.getByRole("heading", { name: "Evaluation loop" }).closest("section")!;
    expect(within(loop).getByText("Cycle 1")).toBeInTheDocument();
    expect(within(loop).getByText("goal met")).toBeInTheDocument();
    expect(screen.getAllByText(/read_source/).length).toBeGreaterThan(0);
    expect(screen.getByText("MCP tool calls")).toBeInTheDocument();
    expect(screen.getAllByText(/us\.anthropic\.claude-sonnet-5-5/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Amazon Bedrock/).length).toBeGreaterThan(0);
  });

  it("shows what a running run is doing now and can cancel it", async () => {
    const running = { ...run, status: "running", current_step: "QA agent calling run_tests (MCP)", result: "" };
    const fetchMock = mockApi([
      [/\/cancel$/, { id: run.id, status: "cancelling" }],
      [/\/agents\/runs\/\d+$/, running],
    ]);
    render(<App />);
    const status = await screen.findByRole("status");
    expect(within(status).getByText("QA agent calling run_tests (MCP)")).toBeInTheDocument();
    await userEvent.click(within(status).getByRole("button", { name: "Cancel run" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u, init]) => String(u).endsWith(`/agents/runs/${run.id}/cancel`) && init?.method === "POST"),
      ).toBe(true),
    );
  });

  it("labels a timed-out run with its reason", async () => {
    const timedOut = { ...run, status: "timed_out", error: "Stopped after 20 min (run_timeout_s). Last step: Supervisor waiting for claude-opus-5-5" };
    mockApi([[/\/agents\/runs\/\d+$/, timedOut]]);
    render(<App />);
    expect(await screen.findByText("Timed out")).toBeInTheDocument();
    expect(screen.getByRole("alert", { name: "" })).toHaveTextContent("run_timeout_s");
  });

  it("evaluates models across all four providers", async () => {
    render(<App />);
    const panel = (await screen.findByRole("heading", { name: "Model evaluation" })).closest("section")!;
    for (const name of ["Anthropic API", "OpenAI API", "Ollama (local)"]) {
      expect(await within(panel).findByText(name)).toBeInTheDocument();
    }
    expect(within(panel).getAllByText("Amazon Bedrock")).toHaveLength(2);
    expect(within(panel).getByText("Llama 4 Maverick 17B")).toBeInTheDocument();
    expect(within(panel).getByRole("columnheader", { name: "Tool calls OK" })).toBeInTheDocument();
  });

  it("defaults to the cheapest model and benchmarks a mission on every available provider", async () => {
    const fetchMock = mockApi([[/\/agents\/benchmark/, { queued: [{ id: 9, provider: "openai", model: "gpt-6-luna" }], skipped: [] }]]);
    render(<App />);
    const model = await screen.findByRole("combobox", { name: "Model" });
    await waitFor(() => expect((model as HTMLSelectElement).value).toBe("claude-haiku-5-5"));
    const providerOptions = within(screen.getByRole("combobox", { name: "Provider" })).getAllByRole("option");
    expect(providerOptions.map((o) => o.textContent)).toEqual(["Anthropic API", "Amazon Bedrock", "OpenAI API", "Ollama (local)"]);

    await userEvent.click(await screen.findByRole("button", { name: /Benchmark on 4 providers/ }));
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([u, init]) => /\/agents\/benchmark$/.test(String(u)) && init?.method === "POST");
      expect(JSON.parse(String(post?.[1]?.body)).targets).toEqual([
        { provider: "anthropic", model: "claude-haiku-5-5" },
        { provider: "bedrock", model: "claude-haiku-5-5" },
        { provider: "openai", model: "gpt-6-luna" },
        { provider: "ollama", model: "qwen4:latest" },
      ]);
    });
  });

  it("runs a mission on the provider and model picked in the dropdowns", async () => {
    const fetchMock = mockApi();
    render(<App />);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Provider" }), "bedrock");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Model" }), "claude-opus-5-5");
    await userEvent.click((await screen.findAllByRole("button", { name: "Run mission" }))[0]);
    await waitFor(() => {
      const post = fetchMock.mock.calls.find(([u, init]) => /\/agents\/runs$/.test(String(u)) && init?.method === "POST");
      expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({ provider: "bedrock", model: "claude-opus-5-5" });
    });
  });

  it("greys out Bedrock when no AWS credentials are found", async () => {
    const noAws = {
      ...providerListing,
      providers: providerListing.providers.map((p) =>
        p.id === "bedrock" ? { ...p, available: false, hint: "No AWS credentials found." } : p,
      ),
    };
    mockApi([[/\/agents\/providers/, noAws]]);
    render(<App />);
    const option = await screen.findByRole("option", { name: /Amazon Bedrock \(not set up\)/ });
    expect(option).toBeDisabled();
    expect(screen.getByText(/No AWS credentials found/)).toBeInTheDocument();
  });

  it("starts a mission", async () => {
    const fetchMock = mockApi();
    render(<App />);
    const buttons = await screen.findAllByRole("button", { name: "Run mission" });
    await userEvent.click(buttons[0]);
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u, init]) => /\/agents\/runs$/.test(String(u)) && init?.method === "POST"),
      ).toBe(true),
    );
  });
});
