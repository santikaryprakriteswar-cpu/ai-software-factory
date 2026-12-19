import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { evidence, mockApi, releaseFlow } from "./fixtures";

describe("Release flow", () => {
  beforeEach(() => {
    window.location.hash = "#/release";
  });
  afterEach(() => vi.restoreAllMocks());

  it("shows both operating modes: Kanban for sustaining and the PI release train", async () => {
    mockApi();
    render(<App />);
    expect(await screen.findByRole("heading", { name: /Release flow: Kanban and the PI release train/ })).toBeInTheDocument();
    expect(screen.getByText("Sustaining: Kanban flow")).toBeInTheDocument();
    expect(screen.getByTestId("sle").textContent).toBe(`${releaseFlow.kanban.sle_days!.toFixed(1)} d`);
    const table = screen.getByRole("table", { name: "Releases" });
    for (const r of releaseFlow.releases) expect(within(table).getByText(r.version)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Promotion pipeline" })).toBeInTheDocument();
    expect(screen.getByText(/QA approval \(Part 11 e-signature\)/, { selector: "li" })).toBeInTheDocument();
  });

  it("assembles a validation evidence pack with traceability and a download", async () => {
    mockApi();
    render(<App />);
    const matrix = await screen.findByRole("table", { name: "Traceability matrix" });
    expect(within(matrix).getByText(evidence.matrix[0].requirement)).toBeInTheDocument();
    expect(screen.getByTestId("trace").textContent).toBe("100%");
    const link = screen.getByRole("link", { name: /Download validation summary report/ });
    expect(link.getAttribute("href")).toContain(`/release/${evidence.release}/evidence.md`);
  });

  it("shows readiness for the next release when one is in progress", async () => {
    mockApi();
    render(<App />);
    await screen.findByRole("table", { name: "Releases" });
    if (releaseFlow.readiness) {
      expect(screen.getByTestId("decision").textContent).toBe(releaseFlow.readiness.decision);
      const checks = screen.getByRole("table", { name: "Readiness checks" });
      expect(within(checks).getByText("Requirements fully traced")).toBeInTheDocument();
    }
    // Selecting another release swaps the pipeline view.
    await userEvent.click(screen.getByRole("button", { name: releaseFlow.releases[0].version }));
    expect(await screen.findByText(new RegExp(`Promotion pipeline: .* ${releaseFlow.releases[0].version.replace(/\./g, "\\.")}`))).toBeInTheDocument();
  });
});
