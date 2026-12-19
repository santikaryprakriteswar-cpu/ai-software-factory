import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { hrs } from "../pages/CodeFlowPage";
import { codeFlow, codeFlowDoctor, mockApi } from "./fixtures";

describe("Code flow", () => {
  beforeEach(() => {
    window.location.hash = "#/codeflow";
  });
  afterEach(() => vi.restoreAllMocks());

  it("answers 'faster, but breaking more?' with speed and stability side by side", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Code flow: faster, without breaking more\?/ })).toBeInTheDocument();
    expect(screen.getByTestId("verdict").textContent).toBe(codeFlow.verdict.headline);
    const t = screen.getByRole("table", { name: "Speed and stability" });
    for (const c of codeFlow.verdict.changes) expect(within(t).getByText(c.label)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Change fail rate by month/ })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Median PR size by month: AI-assisted vs without AI/ })).toBeInTheDocument();
    const g = screen.getByRole("list", { name: "Guardrails" });
    expect(within(g).getByText(codeFlow.guardrails[0].title, { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "AI-assisted vs without AI" })).toBeInTheDocument();
  });

  it("splits PR cycle time into stages and shows time to first review and PR size", async () => {
    mockApi();
    render(<App />);
    expect((await screen.findByTestId("pickup")).textContent).toBe(hrs(codeFlow.current.flow.pickup_hours));
    expect(screen.getByTestId("cycle").textContent).toBe(hrs(codeFlow.current.flow.cycle_hours));
    const stages = screen.getByRole("table", { name: "Cycle time by stage" });
    for (const s of codeFlow.stages) expect(within(stages).getByText(s.name)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /^Selected range: Coding/ })).toBeInTheDocument();
    const sizes = screen.getByRole("table", { name: "PR size vs quality" });
    expect(within(sizes).getAllByRole("row")).toHaveLength(codeFlow.buckets.length + 1);
    const recent = screen.getByRole("table", { name: "Latest pull requests" });
    expect(within(recent).getByText(`#${codeFlow.recent[0].number}`)).toBeInTheDocument();
  });

  it("the team filter drives the numbers", async () => {
    mockApi();
    render(<App />);
    await screen.findByTestId("pickup");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Team" }), "doctor");
    await waitFor(() => expect(screen.getByTestId("pickup").textContent).toBe(hrs(codeFlowDoctor.current.flow.pickup_hours)));
    expect(screen.getByText("Cirventis Doctor", { selector: ".panel-sub" })).toBeInTheDocument();
  });
});
