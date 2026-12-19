import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { investment, investmentDoctor, mockApi } from "./fixtures";

const pct0 = (n: number) => `${Math.round(n * 100)}%`;

describe("Investment mix", () => {
  beforeEach(() => {
    window.location.hash = "#/investment";
  });
  afterEach(() => vi.restoreAllMocks());

  it("scores sustaining and new work on the same DORA, velocity and cost metrics", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Investment mix: sustaining vs new/ })).toBeInTheDocument();
    expect(screen.getByTestId("sustaining-share").textContent).toBe(pct0(investment.current.sustaining.capacity_share));
    expect(screen.getByRole("img", { name: /Capacity share by month/ })).toBeInTheDocument();
    const card = screen.getByRole("table", { name: "Investment scorecard" });
    for (const label of ["Deploys per week", "Change lead time", "Change fail rate", "Recovery time", "Items delivered per week", "Cost per item", "AI-assisted items"])
      expect(within(card).getByText(label)).toBeInTheDocument();
    expect(screen.getByTestId("freed-hours").textContent).toContain(investment.freed.hours.toLocaleString("en-US"));
  });

  it("rolls up Program Increments with predictability and dependencies", async () => {
    mockApi();
    render(<App />);
    const pis = await screen.findByRole("table", { name: "Program Increments" });
    for (const p of investment.pis) expect(within(pis).getByText(p.id)).toBeInTheDocument();
    const first = investment.pis[0];
    await userEvent.click(within(pis).getByText(first.id));
    const objs = await screen.findByRole("table", { name: `${first.id} objectives` });
    expect(within(objs).getByText(first.objective_list[0].title)).toBeInTheDocument();
  });

  it("the team filter drives the numbers", async () => {
    mockApi();
    render(<App />);
    const before = (await screen.findByTestId("sustaining-share")).textContent;
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Team" }), "doctor");
    await waitFor(() =>
      expect(screen.getByTestId("sustaining-share").textContent).toBe(pct0(investmentDoctor.current.sustaining.capacity_share)),
    );
    expect(before).not.toBe(screen.getByTestId("sustaining-share").textContent);
  });
});
