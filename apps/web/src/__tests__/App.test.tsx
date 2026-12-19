import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { mockApi } from "./fixtures";

describe("App navigation", () => {
  beforeEach(() => mockApi());
  afterEach(() => vi.restoreAllMocks());

  it("opens on Business Value and switches between all screens", async () => {
    render(<App />);
    expect(
      screen.getByRole("heading", { name: "Business value of AI-assisted engineering" }),
    ).toBeInTheDocument();

    const screens: [string, RegExp][] = [
      ["DevOps", /DevOps: delivery performance/],
      ["Operations", /Operations: live service health/],
      ["Log Analyzer", /Log analyzer/],
      ["Tasks", /^Tasks$/],
      ["Telehealth", /Telehealth schedule/],
      ["Trials", /Clinical trials/],
    ];
    for (const [tab, heading] of screens) {
      await userEvent.click(screen.getByRole("tab", { name: tab }));
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    }
  });
});
