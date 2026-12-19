import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import devopsLive from "./data/devops_live.json";
import { mockApi } from "./fixtures";

describe("Delivery: live DORA from GitHub", () => {
  beforeEach(() => {
    window.location.hash = "#/delivery";
  });
  afterEach(() => vi.restoreAllMocks());

  it("shows the four keys, deployments and incidents from the connected repository", async () => {
    mockApi([[/\/ops\/devops/, devopsLive]]);
    render(<App />);
    expect(await screen.findByText("Live from GitHub: cirventis/helixvm-web")).toBeInTheDocument();
    const keys = await screen.findByTestId("live-dora");
    expect(within(keys).getByText("25.0%")).toBeInTheDocument(); // 1 of 4 deployments undone
    const deploys = screen.getByRole("table", { name: "Deployments from GitHub" });
    expect(within(deploys).getByText("Failed change")).toBeInTheDocument();
    expect(within(deploys).getByText("Remediation (rework)")).toBeInTheDocument();
    expect(within(deploys).getByText("PR #41")).toBeInTheDocument();
    const incidents = screen.getByRole("table", { name: "Incidents from GitHub" });
    expect(within(incidents).getByText("still open")).toBeInTheDocument();
  });

  it("changes the window and refreshes from GitHub on demand", async () => {
    const fetch = mockApi([[/\/ops\/devops/, devopsLive]]);
    render(<App />);
    await screen.findByTestId("live-dora");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "GitHub window" }), "90");
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => /\/ops\/devops\?days=90/.test(String(u)))).toBe(true));
    await userEvent.click(screen.getByRole("button", { name: "Refresh from GitHub" }));
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => /fresh=true/.test(String(u)))).toBe(true));
  });

  it("explains how to connect when no token is set", async () => {
    mockApi([[/\/ops\/devops/, { configured: false, message: "Set GITHUB_TOKEN and GITHUB_REPOSITORY on the API to show live pipelines.", runs: [], metrics: null, dora: null }]]);
    render(<App />);
    expect(await screen.findByText(/read-only fine-grained token/)).toBeInTheDocument();
  });
});
