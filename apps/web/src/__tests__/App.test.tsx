import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { mockApi } from "./fixtures";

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
      ["Marketplace (B2B)", /Cirventis Marketplace \(B2B\)/],
      ["HelixVM (B2C)", /HelixVM \(B2C\)/],
      ["Provider Network", /Provider network/],
      ["Agent Trace", /Agent trace/],
      ["Delivery (DORA)", /Delivery performance/],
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
    expect(before).toMatch(/97,406/);

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Time range" }), "30d");
    await waitFor(() => expect(screen.getByTestId("net-value").textContent).not.toBe(before));
    expect(screen.getByTestId("net-value").textContent).toMatch(/34,630/);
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
    expect(screen.getAllByText(/claude-opus-5-5/).length).toBeGreaterThan(0);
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
