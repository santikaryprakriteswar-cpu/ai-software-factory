import { useState, type FormEvent } from "react";
import { api, type TaskStatus } from "../api";
import { PageHeader } from "../components/ui";
import { useAsync } from "../components/useAsync";

const STATUSES: TaskStatus[] = ["todo", "in_progress", "in_review", "done"];
const LABEL: Record<TaskStatus, string> = {
  todo: "To do",
  in_progress: "In progress",
  in_review: "In review",
  done: "Done",
};

export function TasksPage() {
  const { data: tasks, error, loading, reload } = useAsync(() => api.listTasks());
  const [title, setTitle] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) {
      setFormError("Title is required");
      return;
    }
    setFormError(null);
    await api.createTask({ title: title.trim() });
    setTitle("");
    await reload();
  }

  async function move(id: number, status: TaskStatus) {
    await api.updateTask(id, { status });
    await reload();
  }

  return (
    <section>
      <PageHeader title="Engineering backlog" sub="Synced with Jira. Every card is a Claude Code workflow: /implement-ticket, /fix-bug, /new-integration." />
      <form onSubmit={onCreate} className="row">
        <input
          aria-label="New task title"
          placeholder="New task…"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
        <button type="submit" className="primary">Add</button>
      </form>
      {formError && <p role="alert">{formError}</p>}
      {loading && <p>Loading…</p>}
      {error && <p role="alert">Could not load tasks: {error}</p>}
      <div className="board">
        {STATUSES.map((s) => (
          <div key={s} className="column" data-testid={`col-${s}`}>
            <h3>{LABEL[s]}</h3>
            {(tasks ?? [])
              .filter((t) => t.status === s)
              .map((t) => (
                <article key={t.id} className={`card prio-${t.priority}`}>
                  <strong>{t.title}</strong>
                  {t.jira_key && <span className="tag">{t.jira_key}</span>}
                  <select
                    aria-label={`Status for ${t.title}`}
                    value={t.status}
                    onChange={(e) => move(t.id, e.target.value as TaskStatus)}
                  >
                    {STATUSES.map((o) => (
                      <option key={o} value={o}>
                        {LABEL[o]}
                      </option>
                    ))}
                  </select>
                </article>
              ))}
          </div>
        ))}
      </div>
    </section>
  );
}
