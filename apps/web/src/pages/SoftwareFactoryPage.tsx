import { useCallback, useEffect, useState } from "react";
import {
  factory,
  type FactoryConfig,
  type FactoryRound,
  type FactoryRun,
  type FactoryRunDetail,
  type FactoryStage,
  type JiraStory,
} from "../api";
import { ProviderPicker, useProviderPick } from "../components/ProviderPicker";
import { Loading, PageHeader, Panel, Stat } from "../components/ui";

const STAGE_LABEL: Record<string, string> = {
  intake: "Jira story",
  requirements: "Requirements",
  approval: "Spec sign-off",
  architecture: "Architecture",
  reproduce: "Reproduce bug",
  development: "Development",
  testing: "Tests",
  review: "Review",
  pr: "Pull request",
  ci: "CI",
  jira: "Jira update",
};
const STAGE_AGENT: Record<string, string> = {
  intake: "Requirements agent",
  requirements: "Requirements agent",
  approval: "Product owner",
  architecture: "Architecture agent",
  reproduce: "Test agent",
  development: "Coding agent",
  testing: "Test agent",
  review: "Reviewer agent",
  pr: "PR agent",
  ci: "CI agent",
  jira: "CI agent",
};
const STATUS_LABEL: Record<string, string> = {
  queued: "queued",
  running: "running",
  awaiting_approval: "waiting for spec sign-off",
  succeeded: "finished",
  failed: "failed",
  cancelled: "cancelled",
  rejected: "spec rejected",
};
const live = (s: string) => s === "queued" || s === "running";
const usd = (n: number) => `$${n.toFixed(n < 1 ? 4 : 2)}`;
const tok = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : `${n}`);
const secs = (ms?: number) => (ms == null ? "" : ms >= 60000 ? `${(ms / 60000).toFixed(1)} min` : `${(ms / 1000).toFixed(1)} s`);
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");
const dot = (s: string) =>
  s === "succeeded" || s === "done" || s === "success" ? "succeeded" : s === "failed" || s === "failure" || s === "rejected" ? "failed" : s === "running" || s === "queued" || s === "pending" ? "running" : "";

function Ready({ label, r }: { label: string; r: { ready: boolean; detail: string } }) {
  return (
    <span className="small" style={{ marginRight: "1.25rem" }}>
      <span className={`status-dot ${r.ready ? "succeeded" : "failed"}`} aria-hidden /> <strong>{label}</strong>{" "}
      <span className="muted">{r.detail}</span>
    </span>
  );
}

// ---------------------------------------------------------------- start a run
function StartPanel({ cfg, onStarted }: { cfg: FactoryConfig | null; onStarted: (id: number) => void }) {
  const pickState = useProviderPick();
  const [stories, setStories] = useState<JiraStory[] | null>(null);
  const [storyErr, setStoryErr] = useState("");
  const [key, setKey] = useState("");
  const [push, setPush] = useState(true);
  const [readOnly, setReadOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    factory.stories().then(
      (r) => {
        setStories(r.stories);
        setReadOnly(!r.allow_write);
        const pick = r.stories.find((s) => s.key === r.default_key) ?? r.stories[0];
        setKey((k) => k || pick?.key || r.default_key || "");
      },
      (e: Error) => {
        setStories([]);
        setStoryErr(e.message);
      },
    );
  }, []);

  const story = stories?.find((s) => s.key === key);
  const start = async () => {
    if (!pickState.pick || !key) return;
    setBusy(true);
    setErr("");
    try {
      const r = await factory.start(key.trim().toUpperCase(), pickState.pick.provider, pickState.pick.model, push);
      onStarted(r.id);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title="Take a Jira story to a pull request"
      sub="Seven agents, one human sign-off on the spec, and a human merge at the end."
    >
      {cfg && (
        <div style={{ marginBottom: "0.75rem" }}>
          <Ready label="Jira" r={cfg.jira} />
          <Ready label="GitHub" r={cfg.github} />
          <Ready label="Git remote" r={cfg.git} />
        </div>
      )}
      <div className="factory-start">
        <label className="filter">
          <span>Jira story</span>
          {stories && stories.length > 0 ? (
            <select aria-label="Jira story" value={key} onChange={(e) => setKey(e.target.value)}>
              {stories.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.key} · {s.summary} ({s.type}, {s.status})
                </option>
              ))}
            </select>
          ) : (
            <input aria-label="Jira key" placeholder="HVM-123" value={key} onChange={(e) => setKey(e.target.value)} />
          )}
        </label>
        <ProviderPicker state={pickState} compact />
        <label className="filter" style={{ flexDirection: "row", alignItems: "center", gap: "0.4rem" }}>
          <input type="checkbox" checked={push} onChange={(e) => setPush(e.target.checked)} aria-label="Open the pull request on GitHub" />
          <span>{push ? "Push the branch and open the pull request on GitHub" : "Rehearsal on this machine: no push, no PR, Jira unchanged"}</span>
        </label>
        <button className="primary" disabled={busy || !key || !pickState.pick} onClick={() => void start()}>
          {busy ? "Starting…" : "Start the factory"}
        </button>
      </div>
      {storyErr && <p className="muted small">Jira: {storyErr}</p>}
      {readOnly && (
        <p className="small muted">
          Jira is read-only (JIRA_ALLOW_WRITE=false): the factory reads the story but does not comment on it or move it. The comment it
          would post is shown on the run.
        </p>
      )}
      {story && (
        <details style={{ marginTop: "0.5rem" }}>
          <summary className="small">
            Story text from Jira:{" "}
            <a href={story.url} target="_blank" rel="noreferrer">
              {story.key}
            </a>
          </summary>
          <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{story.description || "(no description)"}</pre>
        </details>
      )}
      {err && <p role="alert" className="bad-text">{err}</p>}
    </Panel>
  );
}

// ---------------------------------------------------------------- the pipeline
/** Re-renders every second while `on`, so elapsed times tick. */
function useNow(on: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [on]);
  return now;
}

const clock = (ms: number) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  return s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min` : s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
};

const toSpec = (e: { preventDefault: () => void }) => {
  e.preventDefault();
  document.getElementById("factory-spec")?.scrollIntoView({ behavior: "smooth" });
};

function Stepper({ run }: { run: FactoryRunDetail }) {
  const st = run.artifacts.stages ?? {};
  const yours = run.status === "awaiting_approval";
  const now = useNow(live(run.status) || yours);
  return (
    <ol className="factory-steps" aria-label="Factory stages">
      {run.stages.map((s) => {
        const x: FactoryStage | undefined = st[s];
        let status: string = x?.status ?? "waiting";
        if (s === "approval" && yours) status = "yours";
        const running = status === "running" && live(run.status);
        const since = x?.started_at ? now - Date.parse(x.started_at) : 0;
        const label = status === "yours" ? "waiting for you" : status === "running" ? (running ? "working" : "stopped") : status === "waiting" ? "" : status;
        const time = running || status === "yours" ? ` · ${clock(since)}` : x?.duration_ms ? ` · ${secs(x.duration_ms)}` : "";
        return (
          <li key={s} className={`factory-step ${status}`} aria-current={running || status === "yours" ? "step" : undefined}>
            <div className="factory-step-head">
              <span className={`status-dot ${dot(status === "yours" ? "pending" : status)}`} aria-hidden /> {STAGE_LABEL[s] ?? s}
            </div>
            <div className="small muted">{STAGE_AGENT[s]}</div>
            <div className="small">
              {label}
              {time}
            </div>
            {status === "yours" ? (
              <a className="small" href="#factory-spec" onClick={toSpec}>
                Review and approve ↓
              </a>
            ) : (
              x?.note && <div className="small muted factory-note">{x.note}</div>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** "Now: Requirements agent waiting for claude-haiku-5-5 · Requirements for 42 s" while a phase runs. */
function NowLine({ run }: { run: FactoryRunDetail }) {
  const yours = run.status === "awaiting_approval";
  const on = live(run.status) || yours;
  const now = useNow(on);
  if (!on) return null;
  const stage = STAGE_LABEL[run.stage] ?? run.stage;
  const st = run.artifacts.stages?.[run.stage];
  const since = st?.started_at ? now - Date.parse(st.started_at) : 0;
  return (
    <p className={`factory-now ${yours ? "yours" : ""}`} role="status">
      {yours ? (
        <>
          <strong>Waiting for you:</strong> read the spec below, then approve it, send it back with notes, or reject it.{" "}
          <a href="#factory-spec" onClick={toSpec}>
            Go to the spec ↓
          </a>
        </>
      ) : (
        <>
          <span className="status-dot running" aria-hidden /> <strong>Now:</strong> {run.current_step || `${stage}…`} · {stage} for {clock(since)}
          {since > 240000 && " · one step this long usually means a slow model call; the watchdog ends the run if nothing moves"}
        </>
      )}
    </p>
  );
}

function SpecPanel({ run, onChanged }: { run: FactoryRunDetail; onChanged: () => void }) {
  const spec = run.artifacts.spec;
  const [approver, setApprover] = useState(() => localStorage.getItem("factory.approver") ?? "");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (!spec) return null;
  const waiting = run.status === "awaiting_approval";
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr("");
    try {
      await fn();
      onChanged();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div id="factory-spec">
      <Panel
        title="Spec from the requirements agent"
      sub={
        run.approved_by
          ? `Signed off by ${run.approved_by} · ${when(run.approved_at)}`
          : waiting
            ? "Nothing is coded until a person signs this off."
            : undefined
      }
      actions={<span className={`pill ${spec.risk === "high" ? "blocked" : spec.risk === "medium" ? "warn" : "ok"}`}>risk {spec.risk}</span>}
    >
      <p>
        <em>{spec.user_story}</em>
      </p>
      <table className="compact">
        <thead>
          <tr>
            <th>ID</th>
            <th>Scenario</th>
            <th>Given</th>
            <th>When</th>
            <th>Then</th>
          </tr>
        </thead>
        <tbody>
          {spec.scenarios.map((s) => (
            <tr key={s.id}>
              <td>
                <strong>{s.id}</strong>
              </td>
              <td>{s.title}</td>
              <td>{s.given}</td>
              <td>{s.when}</td>
              <td>{s.then}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="grid-2" style={{ marginTop: "0.75rem" }}>
        <div className="small">
          <strong>Out of scope</strong>
          <ul>{spec.out_of_scope.length ? spec.out_of_scope.map((x) => <li key={x}>{x}</li>) : <li>None</li>}</ul>
        </div>
        <div className="small">
          <strong>Open questions</strong>
          <ul>{spec.open_questions.length ? spec.open_questions.map((x) => <li key={x}>{x}</li>) : <li>None</li>}</ul>
          <strong>Risk:</strong> {spec.risk_reason}
        </div>
      </div>
      {(run.artifacts.spec_history ?? []).length > 0 && (
        <p className="small muted">Revised {run.artifacts.spec_history!.length} time(s). Last notes: “{run.artifacts.spec_history!.at(-1)!.notes}”</p>
      )}
      {waiting && (
        <div className="factory-approve">
          <label className="filter">
            <span>Signed off by</span>
            <input aria-label="Signed off by" placeholder="Name, role" value={approver} onChange={(e) => setApprover(e.target.value)} />
          </label>
          <button
            className="primary"
            disabled={busy || approver.trim().length < 2}
            onClick={() =>
              void act(() => {
                localStorage.setItem("factory.approver", approver.trim());
                return factory.approve(run.id, approver.trim());
              })
            }
          >
            Approve spec and build
          </button>
          <label className="filter" style={{ flex: 1 }}>
            <span>Notes for the requirements agent</span>
            <input aria-label="Notes" placeholder="What to change" value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
          <button disabled={busy || notes.trim().length < 3} onClick={() => void act(() => factory.revise(run.id, notes.trim()))}>
            Send back
          </button>
          <button disabled={busy || notes.trim().length < 3} onClick={() => void act(() => factory.reject(run.id, notes.trim()))}>
            Reject
          </button>
        </div>
      )}
      {err && <p role="alert" className="bad-text">{err}</p>}
      </Panel>
    </div>
  );
}

function DesignPanel({ run }: { run: FactoryRunDetail }) {
  const d = run.artifacts.design;
  if (!d) return null;
  return (
    <Panel title="Design from the architecture agent" sub={d.summary}>
      <div className="grid-2">
        <div>
          <table className="compact">
            <thead>
              <tr>
                <th>File</th>
                <th>Change</th>
              </tr>
            </thead>
            <tbody>
              {d.files.map((f) => (
                <tr key={f.path}>
                  <td>
                    <code>{f.path}</code>
                  </td>
                  <td>{f.change}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small">
            <strong>Data changes:</strong> {d.data_changes}
          </p>
        </div>
        <div>
          <strong className="small">API contract</strong>
          <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{d.api_contract}</pre>
          {d.risks.length > 0 && (
            <ul className="small">
              {d.risks.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Panel>
  );
}

function ReproducePanel({ run }: { run: FactoryRunDetail }) {
  const r = run.artifacts.reproduce;
  if (!r) return null;
  return (
    <Panel
      title="Bug reproduced before the fix"
      sub={
        r.reproduced
          ? "The test agent wrote the regression tests first. The factory ran them on the unchanged code and they failed, as they should."
          : "None of the new regression tests failed on the unchanged code, so the bug is not proven. The PR will say so."
      }
      actions={<span className={`pill ${r.reproduced ? "ok" : "blocked"}`}>{r.reproduced ? "reproduced" : "not reproduced"}</span>}
    >
      <ul className="small">
        {r.failing_before_fix.map((t) => (
          <li key={t}>
            <code>{t}</code> failed before the fix
          </li>
        ))}
      </ul>
      {r.commit && (
        <p className="small muted">
          Red test committed on its own as <code>{r.commit.slice(0, 7)}</code>, so the branch history shows the test came first.
        </p>
      )}
    </Panel>
  );
}

function RoundPanel({ r, last }: { r: FactoryRound; last: boolean }) {
  const t = r.tests;
  const green = t.exit_code === 0 && !t.failed && !t.errors;
  return (
    <Panel
      title={`Round ${r.round}: build, test, review`}
      sub={r.gate ? (r.gate.ok ? "All gates passed" : `Sent back: ${r.gate.reasons.join("; ")}`) : "In progress"}
      actions={r.review && <span className={`pill ${r.review.verdict === "approve" ? "ok" : "warn"}`}>{r.review.verdict === "approve" ? "approved" : "changes requested"}</span>}
      className={last ? "" : "muted-panel"}
    >
      <div className="grid-4">
        <Stat label="Tests passed" value={`${t.passed ?? 0}`} sub={green ? "pytest green" : t.summary || `exit ${t.exit_code}`} />
        <Stat label="Failed / errors" value={`${(t.failed ?? 0) + (t.errors ?? 0)}`} sub={(t.failing ?? []).slice(0, 2).join(", ")} />
        <Stat label="ruff · format · mypy" value={r.lint.ok ? "clean" : "failing"} sub={["ruff", "format", "mypy"].filter((k) => r.lint[k as "ruff"] !== "ok").join(", ")} />
        <Stat
          label="Scenarios with a test"
          value={`${r.traceability.filter((x) => x.tests.length).length} / ${r.traceability.length}`}
          sub="read from the test code"
        />
      </div>
      <table className="compact" style={{ marginTop: "0.75rem" }}>
        <thead>
          <tr>
            <th>Scenario</th>
            <th>Covered by</th>
          </tr>
        </thead>
        <tbody>
          {r.traceability.map((x) => (
            <tr key={x.scenario}>
              <td>
                <strong>{x.scenario}</strong> {x.title}
              </td>
              <td>{x.tests.length ? x.tests.map((n) => <code key={n} style={{ display: "block" }}>{n}</code>) : <span className="pill blocked">no test</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {r.review && (
        <div style={{ marginTop: "0.75rem" }}>
          <strong className="small">Reviewer agent:</strong> <span className="small">{r.review.summary}</span>
          {r.review.findings.length > 0 && (
            <ul className="small">
              {r.review.findings.map((f, i) => (
                <li key={i}>
                  <span className={`pill ${f.severity === "blocker" || f.severity === "major" ? "blocked" : "warn"}`}>{f.severity}</span> <code>{f.file}</code> {f.comment}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {r.dev_report && (
        <details>
          <summary className="small">Coding agent report</summary>
          <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{r.dev_report}</pre>
        </details>
      )}
    </Panel>
  );
}

function DiffPanel({ run }: { run: FactoryRunDetail }) {
  const [diff, setDiff] = useState<string | null>(null);
  const files = run.artifacts.files ?? [];
  if (!files.length) return null;
  return (
    <Panel
      title={`Code change on ${run.branch || "the factory branch"}`}
      sub={`${files.length} file(s): ${files.join(", ")}`}
      actions={
        <span>
          <button className="link" onClick={() => void factory.patch(run.id).then(setDiff)}>
            {diff == null ? "Show diff" : "Refresh diff"}
          </button>{" "}
          · <a href={factory.patchUrl(run.id)} download={`${run.issue_key}.patch`}>Download .patch</a>
        </span>
      }
    >
      {diff != null && <pre className="factory-diff">{diff || "(no changes)"}</pre>}
    </Panel>
  );
}

function DeliveryPanel({ run }: { run: FactoryRunDetail }) {
  const { pr, ci, jira } = run.artifacts;
  if (!pr) return null;
  return (
    <Panel
      title="Pull request, CI and Jira"
      sub={
        pr.pushed
          ? pr.draft
            ? "Opened as a draft: the gates did not all pass. A person decides."
            : "Ready for a person to review and merge. The factory cannot merge."
          : "Committed on the factory branch on this machine. Nothing was pushed."
      }
    >
      <div className="grid-3">
        <Stat
          label="Pull request"
          value={pr.url ? <a href={pr.url} target="_blank" rel="noreferrer">#{pr.number}</a> : "local"}
          sub={pr.title}
        />
        <Stat label="CI (GitHub Actions)" value={run.ci_status || (pr.pushed ? "waiting" : "not run")} sub={run.ci_fixes ? `${run.ci_fixes} fix pushed by the factory` : ""} />
        <Stat
          label="Jira"
          value={jira?.read_only ? "read-only" : (jira?.moved_to ?? (jira ? "commented" : pr.pushed ? "pending" : "unchanged"))}
          sub={jira?.read_only ? `${run.issue_key}: comment prepared, not sent` : run.issue_key}
        />
      </div>
      {(ci?.checks ?? []).length > 0 && (
        <table className="compact" style={{ marginTop: "0.75rem" }}>
          <thead>
            <tr>
              <th>Check</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {ci!.checks!.map((c) => (
              <tr key={c.id}>
                <td>{c.url ? <a href={c.url} target="_blank" rel="noreferrer">{c.name}</a> : c.name}</td>
                <td>
                  <span className={`status-dot ${dot(c.conclusion ?? c.status)}`} aria-hidden /> {c.conclusion ?? c.status}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(ci?.failures ?? []).map((f, i) => (
        <details key={i}>
          <summary className="small">CI failure {i + 1}: {f.checks.join(", ")}</summary>
          <pre className="factory-diff">{f.log}</pre>
        </details>
      ))}
      <details>
        <summary className="small">Pull request description</summary>
        <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{pr.body}</pre>
      </details>
      {jira && (
        <details>
          <summary className="small">{jira.read_only ? "Jira comment (not sent: read-only)" : "Jira comment"}</summary>
          <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{jira.comment}</pre>
        </details>
      )}
    </Panel>
  );
}

function AgentsPanel({ run }: { run: FactoryRunDetail }) {
  return (
    <Panel title="Agents on this run" sub="Every call is traced: open Agent Trace for prompts, tool calls and timings.">
      <table className="compact">
        <thead>
          <tr>
            <th>Agent</th>
            <th>Model</th>
            <th>LLM calls</th>
            <th>Tool calls</th>
            <th>Tokens</th>
            <th>Cost</th>
            <th>Time</th>
          </tr>
        </thead>
        <tbody>
          {run.agents.map((a) => (
            <tr key={a.id}>
              <td>{a.name}</td>
              <td>
                <code>{a.model}</code>
              </td>
              <td>{a.llm_calls}</td>
              <td>{a.tool_calls}</td>
              <td>{tok(a.tokens)}</td>
              <td>{usd(a.cost_usd)}</td>
              <td>{secs(a.ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function RunView({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [run, setRun] = useState<FactoryRunDetail | null>(null);
  const load = useCallback(() => factory.run(id).then(setRun, () => setRun(null)), [id]);
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    if (!run || !live(run.status)) return;
    const t = setInterval(() => void load(), 2000);
    return () => clearInterval(t);
  }, [run, load]);
  if (!run) return <Loading what="the run" />;
  const changed = () => {
    void load();
    onChanged();
  };
  const elapsed = (Date.parse(run.finished_at ?? new Date().toISOString()) - Date.parse(run.created_at)) / 1000;
  const rounds = run.artifacts.rounds ?? [];
  return (
    <>
      <Panel
        title={
          <>
            {run.issue_url ? (
              <a href={run.issue_url} target="_blank" rel="noreferrer">
                {run.issue_key}
              </a>
            ) : (
              run.issue_key
            )}{" "}
            {run.issue_summary}
          </>
        }
        sub={
          <>
            <span className={`status-dot ${dot(run.status)}`} aria-hidden /> {STATUS_LABEL[run.status] ?? run.status}
            {run.current_step && live(run.status) ? ` · Now: ${run.current_step}` : ""}
            {run.error ? ` · ${run.error}` : ""}
          </>
        }
        actions={
          <span>
            {(live(run.status) || run.status === "awaiting_approval") && (
              <button onClick={() => void factory.cancel(run.id).then(changed)}>Cancel</button>
            )}{" "}
            <a href="#/agents" className="small">
              Open in Agent Trace (run {run.agent_run_id})
            </a>
          </span>
        }
      >
        <div className="grid-4">
          <Stat label="Elapsed" value={secs(elapsed * 1000)} sub={`started ${when(run.created_at)}`} />
          <Stat label="Model cost" value={usd(run.cost_usd)} sub={`${tok(run.tokens)} tokens · ${run.model_name}`} />
          <Stat label="Calls" value={`${run.llm_calls} LLM · ${run.tool_calls} tools`} sub={run.provider} />
          <Stat label="Branch" value={run.branch ? <code className="small">{run.branch}</code> : "after sign-off"} sub={run.push ? "pushed to GitHub" : "this machine only"} />
        </div>
        <NowLine run={run} />
        <Stepper run={run} />
      </Panel>
      <SpecPanel run={run} onChanged={changed} />
      <DesignPanel run={run} />
      <ReproducePanel run={run} />
      {[...rounds].reverse().map((r, i) => (
        <RoundPanel key={r.round} r={r} last={i === 0} />
      ))}
      <DiffPanel run={run} />
      <DeliveryPanel run={run} />
      {run.llm_calls > 0 && <AgentsPanel run={run} />}
    </>
  );
}

// ---------------------------------------------------------------- page
export function SoftwareFactoryPage() {
  const [cfg, setCfg] = useState<FactoryConfig | null>(null);
  const [runs, setRuns] = useState<FactoryRun[] | null>(null);
  const [sel, setSel] = useState<number | null>(null);

  const loadRuns = useCallback(
    () =>
      factory.runs().then(
        (r) => {
          setRuns(r);
          setSel((s) => s ?? r[0]?.id ?? null);
        },
        () => setRuns([]),
      ),
    [],
  );
  useEffect(() => {
    factory.config().then(setCfg, () => setCfg(null));
    void loadRuns();
  }, [loadRuns]);
  useEffect(() => {
    if (!runs?.some((r) => live(r.status))) return;
    const t = setInterval(() => void loadRuns(), 3000);
    return () => clearInterval(t);
  }, [runs, loadRuns]);

  return (
    <section>
      <PageHeader
        title="Software Factory"
        sub="From a Jira story to a reviewed GitHub pull request: requirements, architecture, coding, test, review, PR and CI agents. A person signs off the spec and merges the PR."
      />
      <StartPanel
        cfg={cfg}
        onStarted={(id) => {
          setSel(id);
          void loadRuns();
        }}
      />
      {cfg && (
        <Panel title="The agents" sub={`Up to ${cfg.settings.max_review_rounds} review rounds and ${cfg.settings.max_ci_fixes} CI fix per story. Least-privilege tools; no agent can merge.`}>
          <div className="factory-agents">
            {cfg.agents.map((a) => (
              <div key={a.id} className="factory-agent">
                <strong>{a.name}</strong>
                <span className="small muted">{a.role.split(": ")[1] ?? a.role}</span>
                <span className="small" title="Model in the Recommended mix">
                  <code>{a.model}</code>
                </span>
                <span className="small muted">{a.tools.length ? a.tools.join(", ") : "no repository tools"}</span>
              </div>
            ))}
          </div>
        </Panel>
      )}
      {runs && runs.length > 0 && (
        <Panel title="Runs">
          <table className="compact">
            <thead>
              <tr>
                <th>Run</th>
                <th>Story</th>
                <th>Status</th>
                <th>Stage</th>
                <th>Pull request</th>
                <th>Cost</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className={r.id === sel ? "selected" : ""} onClick={() => setSel(r.id)} style={{ cursor: "pointer" }}>
                  <td>#{r.id}</td>
                  <td>
                    <strong>{r.issue_key}</strong> {r.issue_summary}
                  </td>
                  <td>
                    <span className={`status-dot ${dot(r.status)}`} aria-hidden /> {STATUS_LABEL[r.status] ?? r.status}
                  </td>
                  <td>{STAGE_LABEL[r.stage] ?? r.stage}</td>
                  <td>{r.pr_url ? <a href={r.pr_url} target="_blank" rel="noreferrer">#{r.pr_number}</a> : r.push ? "" : "not pushed"}</td>
                  <td>{usd(r.cost_usd)}</td>
                  <td className="small">{when(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
      {sel != null && <RunView key={sel} id={sel} onChanged={() => void loadRuns()} />}
    </section>
  );
}
