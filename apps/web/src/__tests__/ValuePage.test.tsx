import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LogAnalyzerPage } from "../pages/LogAnalyzerPage";
import { ValuePage } from "../pages/ValuePage";
import { mockApi } from "./fixtures";

describe("Business value screen", () => {
  beforeEach(() => mockApi());
  afterEach(() => vi.restoreAllMocks());

  it("tells the 12-month story: training dip, payback, positive ROI", async () => {
    render(<ValuePage />);
    expect(await screen.findByTestId("net-value")).toHaveTextContent("97,406");
    expect(screen.getAllByText(/Jul/).length).toBeGreaterThan(0); // payback month
    expect(screen.getAllByText(/2\.5×/).length).toBeGreaterThan(0); // 12-month ROI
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
