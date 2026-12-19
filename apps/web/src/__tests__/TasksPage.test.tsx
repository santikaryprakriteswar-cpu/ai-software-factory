import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TasksPage } from "../pages/TasksPage";

const json = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));

const TASKS = [
  { id: 1, title: "Set up CI", description: "", status: "todo", priority: "high",
    assignee: null, jira_key: "DP-1", created_at: "2026-12-01T00:00:00" },
  { id: 2, title: "Ship v1", description: "", status: "done", priority: "medium",
    assignee: null, jira_key: null, created_at: "2026-12-01T00:00:00" },
];

describe("TasksPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("renders tasks into their status columns", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => json(TASKS));
    render(<TasksPage />);
    expect(await screen.findByText("Set up CI")).toBeInTheDocument();
    expect(screen.getByTestId("col-todo")).toHaveTextContent("Set up CI");
    expect(screen.getByTestId("col-done")).toHaveTextContent("Ship v1");
    expect(screen.getByText("DP-1")).toBeInTheDocument();
  });

  it("validates an empty title", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => json([]));
    render(<TasksPage />);
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Title is required");
  });

  it("creates a task and reloads", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementationOnce(() => json([]))
      .mockImplementationOnce(() => json({ ...TASKS[0], id: 3, title: "New one" }, 201))
      .mockImplementationOnce(() => json([{ ...TASKS[0], id: 3, title: "New one" }]));
    render(<TasksPage />);
    await userEvent.type(screen.getByLabelText("New task title"), "New one");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("New one")).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: "POST" });
  });

  it("shows an error when the API fails", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => json({ detail: "boom" }, 500));
    render(<TasksPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });
});
