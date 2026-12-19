import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { evalDatasets, evalRun, mockApi } from "./fixtures";

describe("Evaluation", () => {
  beforeEach(() => {
    window.location.hash = "#/evaluation";
  });
  afterEach(() => vi.restoreAllMocks());

  it("lists every golden dataset and shows its golden cases", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Evaluation: golden datasets/ })).toBeInTheDocument();
    const grid = await screen.findByRole("list", { name: "Golden datasets" });
    for (const d of evalDatasets.datasets) expect(within(grid).getByText(d.title)).toBeInTheDocument();

    await userEvent.click(within(grid).getByText("Release go / no-go"));
    expect((await screen.findAllByText("RG-01")).length).toBeGreaterThan(0);
    // Opening a golden case shows its rationale (why the expected answer is right).
    await userEvent.click(screen.getAllByRole("button", { name: /RG-01/ })[0]);
    expect(await screen.findByText(/Why this is the golden answer/)).toBeInTheDocument();
  });

  it("shows precision, recall, F1, specificity and a traced case", async () => {
    mockApi();
    render(<App />);
    const grid = await screen.findByRole("list", { name: "Golden datasets" });
    await userEvent.click(within(grid).getByText("Release go / no-go"));
    const matrix = await screen.findByRole("table", { name: "Confusion matrix" });
    expect(within(matrix).getByText(`TP ${evalRun.metrics.tp}`)).toBeInTheDocument();
    expect(within(matrix).getByText(`FP ${evalRun.metrics.fp}`)).toBeInTheDocument();
    for (const label of ["Precision", "Recall", "F1", "Specificity"])
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);

    // RG-01 was a false alarm: the trace explains it.
    const traceRow = (await screen.findAllByRole("button", { name: /RG-01/ })).at(-1)!;
    await userEvent.click(traceRow);
    expect(await screen.findByText(/false alarm: answered block, truth is go/)).toBeInTheDocument();
  });

  it("has a leaderboard and starts an evaluation with the chosen model", async () => {
    const fetch = mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Leaderboard" })).toBeInTheDocument();
    expect((await screen.findAllByText(/GPT-6 Luna/)).length).toBeGreaterThan(0);

    const grid = await screen.findByRole("list", { name: "Golden datasets" });
    await userEvent.click(within(grid).getByText("Release go / no-go"));
    const go = await screen.findByRole("button", { name: /Evaluate on Release go/ });
    await waitFor(() => expect(go).toBeEnabled());
    await userEvent.click(go);
    await waitFor(() => {
      const post = fetch.mock.calls.find(([u, i]) => /\/evals\/runs$/.test(String(u)) && i?.method === "POST");
      expect(post).toBeTruthy();
      const body = JSON.parse(String(post![1]!.body));
      expect(body.dataset).toBe("release-gate");
      expect(body.provider).toBe("anthropic");
      expect(body.model).toBeTruthy();
    });
  });

  it("never shows sample, test or demo data wording", async () => {
    mockApi();
    render(<App />);
    await screen.findByRole("list", { name: "Golden datasets" });
    expect(document.body.textContent).not.toMatch(/sample data|test data|demo data|proof of concept|\bPoC\b/i);
  });
});
