import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { nines } from "../pages/UptimePage";
import { mockApi, observability, tooling, trace, uptime, uptime90 } from "./fixtures";

afterEach(() => vi.restoreAllMocks());

describe("Uptime", () => {
  beforeEach(() => {
    window.location.hash = "#/uptime";
  });

  it("shows availability per service against the SLO, with probes and incidents", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Uptime: availability against the SLO/ })).toBeInTheDocument();
    expect(screen.getByTestId("availability").textContent).toBe(nines(uptime.availability));
    const t = screen.getByRole("table", { name: "Services" });
    for (const s of uptime.services) expect(within(t).getByText(s.service)).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Live probes" })).getByText(uptime.probes[0].name)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /User-impact minutes by month/ })).toBeInTheDocument();
  });

  it("the range filter drives the numbers", async () => {
    mockApi();
    render(<App />);
    await screen.findByTestId("availability");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Time range" }), "90d");
    await waitFor(() => expect(screen.getByTestId("availability").textContent).toBe(nines(uptime90.availability)));
  });
});

describe("Observability", () => {
  beforeEach(() => {
    window.location.hash = "#/observability";
  });

  it("shows the OpenTelemetry + Prometheus + Grafana stack, traces and coverage", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Observability: OpenTelemetry, Prometheus and Grafana/ })).toBeInTheDocument();
    const stack = screen.getByRole("table", { name: "Observability stack" });
    for (const s of observability.stack) expect(within(stack).getByText(s.name)).toBeInTheDocument();
    const cov = screen.getByRole("table", { name: "Telemetry coverage" });
    expect(within(cov).getAllByRole("row")).toHaveLength(observability.coverage.length + 1);
    expect(screen.getByText(/Azure Monitor \(Application Insights\)/)).toBeInTheDocument();
  });

  it("opens a trace as a span waterfall", async () => {
    mockApi();
    render(<App />);
    const traces = await screen.findByRole("table", { name: "Recent traces" });
    await userEvent.click(within(traces).getAllByRole("button")[0]);
    const spans = await screen.findByRole("list", { name: "Trace spans" });
    expect(within(spans).getAllByRole("listitem")).toHaveLength(trace.spans.length);
  });
});

describe("AI tooling", () => {
  beforeEach(() => {
    window.location.hash = "#/tooling";
  });

  it("lists the portfolio with status, adoption and cost", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /AI tooling strategy/ })).toBeInTheDocument();
    const t = screen.getByRole("table", { name: "AI tooling portfolio" });
    for (const x of tooling.tools) expect(within(t).getByText(x.name)).toBeInTheDocument();
    expect(within(t).getByText("retired")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /AI tooling spend by month/ })).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Principles" })).getAllByRole("listitem")).toHaveLength(tooling.principles.length);
  });
});
