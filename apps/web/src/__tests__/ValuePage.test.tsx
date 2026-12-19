import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LogAnalyzerPage } from "../pages/LogAnalyzerPage";
import { ValuePage } from "../pages/ValuePage";
import { mockApi } from "./fixtures";

describe("Business value screen", () => {
  beforeEach(() => mockApi());
  afterEach(() => vi.restoreAllMocks());

  it("shows headline outcomes, ROI and the sample-data banner", async () => {
    render(<ValuePage />);
    expect((await screen.findAllByText("45% faster")).length).toBeGreaterThan(0); // onboarding
    expect(screen.getAllByText("1.8× higher").length).toBeGreaterThan(0); // features/week
    expect(screen.getAllByText("48% lower").length).toBeGreaterThan(0); // cost per item
    expect(await screen.findByText("82.7×")).toBeInTheDocument(); // ROI
    expect(screen.getByRole("note")).toHaveTextContent("SAMPLE DATA");
  });
});

describe("Log analyzer", () => {
  beforeEach(() => mockApi());
  afterEach(() => vi.restoreAllMocks());

  it("runs analysis and renders findings", async () => {
    render(<LogAnalyzerPage />);
    await userEvent.click(screen.getByRole("button", { name: "Analyze with AI" }));
    expect(await screen.findByText(/6× HTTP 503 on \/tasks/)).toBeInTheDocument();
    expect(screen.getByText(/chaos-drill marker/)).toBeInTheDocument();
  });
});
