import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LogAnalyzerPage } from "../pages/LogAnalyzerPage";
import { ValuePage } from "../pages/ValuePage";
import { mockApi, value12m } from "./fixtures";

describe("Business value screen", () => {
  beforeEach(() => mockApi());
  afterEach(() => vi.restoreAllMocks());

  it("tells the 12-month story: training dip, payback, positive ROI", async () => {
    render(<ValuePage />);
    const t = value12m.totals;
    expect(await screen.findByTestId("net-value")).toHaveTextContent(
      Math.round(t.net_value_usd).toLocaleString("en-US"),
    );
    expect(value12m.months.some((m) => m.cumulative_net < 0)).toBe(true); // the dip
    expect(screen.getByText("Month 3")).toBeInTheDocument(); // payback inside a quarter
    expect(screen.getByText("Investor view")).toBeInTheDocument();
    expect(screen.getByTestId("roi")).toHaveTextContent(`${t.roi_multiple}×`);
    expect(screen.getAllByText(new RegExp(`${t.roi_multiple}×`)).length).toBeGreaterThan(0);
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
