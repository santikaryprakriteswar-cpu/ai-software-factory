import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { audit, auditTool, governance, mockApi } from "./fixtures";

describe("AI governance", () => {
  beforeEach(() => {
    window.location.hash = "#/governance";
  });
  afterEach(() => vi.restoreAllMocks());

  it("inventories agents, models, MCP tools and skills with an owner for each", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /AI governance: owners, controls and audit trail/ })).toBeInTheDocument();
    const agents = screen.getByRole("table", { name: "Agent inventory" });
    for (const a of governance.agents) {
      expect(within(agents).getByText(a.id)).toBeInTheDocument();
      expect(within(agents).getAllByText(a.owner).length).toBeGreaterThan(0);
    }
    const models = screen.getByRole("table", { name: "Model registry" });
    expect(within(models).getAllByRole("row")).toHaveLength(governance.models.length + 1);
    expect(screen.getByTestId("approved").textContent).toBe(String(governance.summary.approved_models));
    expect(within(screen.getByRole("table", { name: "MCP tools" })).getByText("read_source")).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Claude Code skills" })).getByText(governance.skills[0].skill)).toBeInTheDocument();
  });

  it("shows controls checked against the repository", async () => {
    mockApi();
    render(<App />);
    const ctl = await screen.findByRole("table", { name: "Controls" });
    for (const c of governance.controls) expect(within(ctl).getByText(c.control)).toBeInTheDocument();
    expect(screen.getByTestId("controls-pass").textContent).toBe(`${governance.summary.controls_pass} of ${governance.summary.controls}`);
  });

  it("filters the audit log by kind", async () => {
    mockApi();
    render(<App />);
    const log = await screen.findByRole("table", { name: "Audit log" });
    expect(within(log).getAllByRole("row")).toHaveLength(audit.events.length + 1);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Audit events" }), "tool");
    await waitFor(() =>
      expect(within(screen.getByRole("table", { name: "Audit log" })).getAllByRole("row")).toHaveLength(auditTool.events.length + 1),
    );
    expect(screen.getByText(auditTool.events[0].target)).toBeInTheDocument();
  });

  it("says so when nothing has been recorded yet", async () => {
    mockApi([[/\/governance\/audit/, { kind: null, events: [] }]]);
    render(<App />);
    expect(await screen.findByTestId("audit-empty")).toBeInTheDocument();
  });
});
