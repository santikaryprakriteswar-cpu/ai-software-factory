import { useCallback, useEffect, useMemo, useState } from "react";
import {
  agents,
  type AgentRun,
  type AgentRunDetail,
  type AgentSpan,
  type AgentStats,
  type CompareRow,
  type MissionCatalog,
  type SpanKind,
} from "../api";
import { ProviderPicker, useProviderPick } from "../components/ProviderPicker";
import { Loading, PageHeader, Panel, Stat } from "../components/ui";

// Identity colours follow the agent everywhere (graph, waterfall, legend). Labels always shown.
const AGENT_COLOR: Record<string, string> = {
  supervisor: "#257de0",
  developer: "#f47230",
  qa: "#00b894",
  devops: "#f2a600",
  evaluator: "#6a4ce2",
  factory: "#8a909a",
  // Software factory (Jira -> PR)
  requirements: "#0f9db3",
  architect: "#257de0",
  coder: "#f47230",
  tester: "#00b894",
  reviewer: "#6a4ce2",
  pr: "#c2477a",
  ci: "#f2a600",
};
const AGENT_NAME: Record<string, string> = {
  supervisor: "Supervisor",
  developer: "Developer",
  qa: "QA automation",
  devops: "DevOps / SRE",
  evaluator: "Evaluator",
  factory: "Factory",
  mcp: "EngineeringPulse MCP server",
  requirements: "Requirements agent",
  architect: "Architecture agent",
  coder: "Coding agent",
  tester: "Test agent",
  reviewer: "Reviewer agent",
  pr: "PR agent",
  ci: "CI agent",
  human: "Product owner",
};
const KIND_LABEL: Record<SpanKind, string> = {
  node: "graph step",
  llm: "LLM call",
  tool: "MCP tool",
  message: "handoff",
  eval: "evaluation",
};

const usd = (n: number | null | undefined, digits = 4) => (n == null ? "–" : `$${n.toFixed(digits)}`);
const tok = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : `${n}`);
const secs = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`);
const live = (s: string) => s === "queued" || s === "running";
const OUTCOME: Record<string, string> = { failed: "Failed", timed_out: "Timed out", cancelled: "Cancelled" };
const BAD = ["failed", "timed_out", "cancelled"];
const PROVIDER_LONG: Record<string, string> = {
  anthropic: "Anthropic API",
  bedrock: "Amazon Bedrock",
  openai: "OpenAI API",
  ollama: "Ollama (local)",
};

/** "Now: QA agent calling run_tests (MCP)" with elapsed time and a Cancel button. */
function LiveStep({ run, onCancelled }: { run: AgentRunDetail; onCancelled: () => void }) {
  const [now, setNow] = useState(() => Date.now());
  const [cancelling, setCancelling] = useState(false);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const elapsed = Math.max(0, Math.round((now - new Date(run.started_at).getTime()) / 1000));
  const last = run.spans[run.spans.length - 1];
  const idle = last ? Math.max(0, elapsed - Math.round((last.started_ms + last.duration_ms) / 1000)) : elapsed;
  const cancel = async () => {
    setCancelling(true);
    try {
      await agents.cancel(run.id);
      onCancelled();
    } finally {
      setCancelling(false);
    }
  };
  return (
    <div className="live-step" role="status">
      <span className="status-dot running" aria-hidden />
      <span>
        <strong>Now:</strong> {run.current_step || "starting"}
      </span>
      <span className="muted small">
        {Math.floor(elapsed / 60)}m {String(elapsed % 60).padStart(2, "0")}s elapsed
        {idle >= 30 ? ` · last step finished ${idle}s ago` : ""}
      </span>
      <button type="button" onClick={() => void cancel()} disabled={cancelling}>
        {cancelling ? "Cancelling…" : "Cancel run"}
      </button>
    </div>
  );
}

export function AgentTracePage() {
  const [catalog, setCatalog] = useState<MissionCatalog | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [stats, setStats] = useState<AgentStats | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<AgentRunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState<string | null>(null);
  const picker = useProviderPick();
  const ready = picker.info?.available ?? false;

  const refreshList = useCallback(async () => {
    try {
      const [r, s] = await Promise.all([agents.runs(), agents.stats()]);
      setRuns(r);
      setStats(s);
      setSelected((cur) => cur ?? r[0]?.id ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    agents.missions().then(setCatalog, (e) => setError(String(e)));
    void refreshList();
  }, [refreshList]);

  // Load the selected run; poll while it is running.
  useEffect(() => {
    if (selected == null) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const d = await agents.run(selected);
        if (stop) return;
        setDetail(d);
        void refreshList(); // keeps the run history card in step with the run
        if (live(d.status)) timer = setTimeout(tick, 2000);
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : String(e));
      }
    };
    void tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [selected, refreshList]);

  const launch = async (mission: string) => {
    setStarting(mission);
    setError(null);
    try {
      if (!picker.pick) return;
      const { id } = await agents.start(mission, picker.pick.provider, picker.pick.model);
      setSelected(id);
      await refreshList();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setStarting(null);
    }
  };

  return (
    <section>
      <PageHeader
        title="Agent trace: the AI software factory"
        sub="LangGraph supervisor → specialist agents (developer, QA, DevOps) → evaluator. Agents act through MCP tools; the evaluator scores each cycle and sends the supervisor back to reason again until the goal is met."
      />

      {catalog && !catalog.providers.some((p) => p.available) && (
        <p role="alert" className="banner warn">
          Agents are offline: no model provider is set up. Add ANTHROPIC_API_KEY, OPENAI_API_KEY or
          AWS credentials for Amazon Bedrock to .env at the repo root and restart the API, or start
          Ollama with a model that supports tool calling.
        </p>
      )}
      {error && (
        <p role="alert" className="banner bad">
          {error}
        </p>
      )}

      {stats && <FactoryStats s={stats} />}

      <Panel
        title="Missions"
        sub={
          catalog
            ? `Each mission runs up to ${catalog.settings.max_iterations} reason → act → evaluate cycles; the goal is met at an evaluator score of ${catalog.settings.eval_threshold} or more.`
            : undefined
        }
      >
        <div className="run-on">
          <strong>Run on</strong>
          <ProviderPicker state={picker} />
        </div>
        {!catalog ? (
          <Loading what="missions" />
        ) : (
          <div className="mission-grid">
            {catalog.missions.map((m) => (
              <article key={m.id} className="mission">
                <div className="mission-top">
                  <span className="pill">{m.area}</span>
                  <span className="agent-dots">
                    {m.agents.map((a) => (
                      <span key={a} className="agent-chip" style={{ borderColor: AGENT_COLOR[a] }}>
                        <i style={{ background: AGENT_COLOR[a] }} />
                        {AGENT_NAME[a]}
                      </span>
                    ))}
                  </span>
                </div>
                <h4>{m.title}</h4>
                <p className="muted small">{m.goal}</p>
                <details className="small">
                  <summary>Evaluation rubric ({m.rubric.length})</summary>
                  <ol>
                    {m.rubric.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ol>
                </details>
                <button
                  className="primary"
                  disabled={!ready || starting !== null}
                  onClick={() => void launch(m.id)}
                >
                  {starting === m.id ? "Starting…" : "Run mission"}
                </button>
              </article>
            ))}
          </div>
        )}
      </Panel>

      <div className="trace-layout">
        <Panel title="Run history" sub="Every run is stored with its full trace." className="run-list">
          {runs.length === 0 ? (
            <p className="muted">No runs yet. Start a mission above.</p>
          ) : (
            <ul className="runs">
              {runs.map((r) => (
                <li key={r.id}>
                  <button aria-pressed={r.id === selected} onClick={() => setSelected(r.id)}>
                    <span className={`status-dot ${r.status}`} aria-hidden />
                    <span className="run-title">
                      #{r.id} {r.title}
                    </span>
                    <span className="muted small">
                      <span className={`prov-badge ${r.provider}`}>{PROVIDER_SHORT[r.provider] ?? r.provider}</span>{" "}
                      {r.status === "succeeded" ? (r.goal_met ? "goal met" : "budget spent") : r.status.replace("_", " ")} ·{" "}
                      {r.iterations} cycle{r.iterations === 1 ? "" : "s"} · {usd(r.cost_usd, 3)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <div className="run-detail">
          {detail ? <RunDetail run={detail} catalog={catalog} onChanged={() => void refreshList()} /> : selected != null && <Loading what="run" />}
        </div>
      </div>

      <ModelEvaluation
        catalog={catalog}
        focus={detail?.mission ?? null}
        version={runs.filter((r) => !live(r.status)).length}
        onQueued={(id) => {
          setSelected(id);
          void refreshList();
        }}
      />
    </section>
  );
}

function FactoryStats({ s }: { s: AgentStats }) {
  return (
    <div className="hero-stats">
      <Stat label="Agent runs" value={s.runs} sub={`${s.finished} finished`} />
      <Stat
        label="Goal met"
        value={s.success_rate == null ? "–" : `${Math.round(s.success_rate * 100)}%`}
        sub={`${s.goal_met} of ${s.finished} runs`}
        tone={s.success_rate != null && s.success_rate >= 0.8 ? "good" : undefined}
      />
      <Stat label="Avg evaluator score" value={s.avg_eval_score == null ? "–" : s.avg_eval_score.toFixed(2)}
        sub={s.avg_iterations == null ? "" : `${s.avg_iterations} cycles per run`} />
      <Stat label="Tokens" value={tok(s.tokens_in + s.tokens_out)} sub={`${tok(s.tokens_in)} in · ${tok(s.tokens_out)} out`} />
      <Stat label="Model spend" value={usd(s.cost_usd, 2)} sub={`${usd(s.avg_cost_usd, 3)} per run`} />
    </div>
  );
}

function RunDetail({
  run,
  catalog,
  onChanged,
}: {
  run: AgentRunDetail;
  catalog: MissionCatalog | null;
  onChanged: () => void;
}) {
  const evals = run.spans.filter((s) => s.kind === "eval");
  const mission = catalog?.missions.find((m) => m.id === run.mission);
  const start = run.spans.find((s) => s.name === "start")?.content?.models as Record<string, string> | undefined;
  const modelOf = (a: string) => start?.[a] ?? catalog?.agents.find((x) => x.id === a)?.model ?? "";
  return (
    <>
      <Panel
        title={
          <>
            <span className={`status-dot ${run.status}`} aria-hidden /> Run #{run.id}: {run.title}
          </>
        }
        sub={`Started ${new Date(run.started_at).toLocaleString()} · ${PROVIDER_LONG[run.provider] ?? run.provider} · ${run.model_name}`}
        className="hero"
      >
        <div className="hero-stats compact">
          <Stat
            label="Outcome"
            value={live(run.status) ? "Running…" : (OUTCOME[run.status] ?? (run.goal_met ? "Goal met" : "Not met"))}
            tone={BAD.includes(run.status) ? "bad" : run.goal_met ? "good" : undefined}
            sub={run.eval_score == null ? "" : `evaluator score ${run.eval_score.toFixed(2)}`}
          />
          <Stat label="Reason → act → eval cycles" value={run.iterations} />
          <Stat label="Tokens in / out" value={`${tok(run.tokens_in)} / ${tok(run.tokens_out)}`} sub={`${run.llm_calls} LLM calls`} />
          <Stat label="Cost" value={usd(run.cost_usd)} sub="list price per model" />
          <Stat label="MCP tool calls" value={run.tool_calls} sub={run.duration_s == null ? "" : `${run.duration_s} s total`} />
        </div>
        {live(run.status) && <LiveStep run={run} onCancelled={onChanged} />}
        <p className="small muted">Models: {run.models.length ? run.models.join(", ") : "–"}</p>
        {run.error && (
          <p role="alert" className="banner bad">
            {run.error}
          </p>
        )}
      </Panel>

      {run.mission === "software-factory" ? (
        <Panel title="Software factory run" sub="Seven agents in fixed stages: requirements, spec sign-off, architecture, coding, tests, review, pull request and CI.">
          <p className="small">
            Stages, the spec, the diff, test evidence and the pull request are on the <a href="#/factory">Jira to PR</a> screen. Every model and
            tool call of the run is in the timeline below.
          </p>
        </Panel>
      ) : (
        <Panel title="How the agents talked" sub="Arrows carry handoff and MCP call counts for this run. The dashed loop is the evaluator sending work back.">
          <AgentGraph run={run} active={mission?.agents ?? []} modelOf={modelOf} />
        </Panel>
      )}

      {evals.length > 0 && (
        <Panel title="Evaluation loop" sub="LLM-as-judge scores each rubric criterion after every cycle.">
          <EvalLoop evals={evals} />
        </Panel>
      )}

      <Panel title="Trace" sub="Every step in order. Open a row to see the prompt, tool arguments, results and token usage.">
        <Waterfall spans={run.spans} />
      </Panel>

      {run.result && (
        <Panel title="Final answer to the engineering leader">
          <Markdown text={run.result} />
        </Panel>
      )}
    </>
  );
}

// ---------------------------------------------------------------- model evaluation
const PROVIDER_SHORT: Record<string, string> = {
  anthropic: "Anthropic",
  bedrock: "Bedrock",
  openai: "OpenAI",
  ollama: "Ollama",
};
const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);

function ModelEvaluation({
  catalog,
  focus,
  version,
  onQueued,
}: {
  catalog: MissionCatalog | null;
  focus: string | null;
  version: number;
  onQueued: (firstId: number) => void;
}) {
  const [scope, setScope] = useState<string>("all");
  const [rows, setRows] = useState<CompareRow[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (focus && scope === "all") setScope(focus);
    // only follow the first selected run; afterwards the user owns the scope
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus]);
  useEffect(() => {
    agents.compare(scope === "all" ? undefined : scope).then((r) => setRows(r.rows), () => setRows([]));
  }, [scope, version]);

  const targets = (catalog?.providers ?? [])
    .filter((p) => p.available && p.default_model)
    .map((p) => ({ provider: p.id, model: p.default_model }));

  const benchmark = async () => {
    if (scope === "all" || targets.length === 0) return;
    setBusy(true);
    setNote(null);
    try {
      const r = await agents.benchmark(scope, targets);
      setNote(
        `Queued ${r.queued.length} run${r.queued.length === 1 ? "" : "s"}` +
          (r.skipped.length ? `; skipped ${r.skipped.map((x) => `${x.provider} (${x.reason})`).join(", ")}` : "") +
          ". Rows update as runs finish.",
      );
      if (r.queued[0]) onQueued(r.queued[0].id);
    } catch (e) {
      setNote(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const list = rows ?? [];
  const maxCost = Math.max(1e-9, ...list.map((r) => r.avg_cost_usd ?? 0));
  const maxDur = Math.max(1, ...list.map((r) => r.avg_duration_s ?? 0));
  const bar = (v: number | null, max: number, color: string) => (
    <span className="score-bar wide" aria-hidden>
      <i style={{ width: `${Math.round(((v ?? 0) / max) * 100)}%`, background: color }} />
    </span>
  );
  const missionTitle = catalog?.missions.find((m) => m.id === scope)?.title;

  return (
    <Panel
      title="Model evaluation"
      sub="Every finished run, grouped by provider and model: judge score, goal met, MCP tool-call success, latency and cost. Best quality first, cheaper first among equals."
    >
      <div className="eval-bar">
        <label className="filter">
          <span>Mission</span>
          <select aria-label="Evaluation mission" value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="all">All missions</option>
            {catalog?.missions.map((m) => (
              <option key={m.id} value={m.id}>
                {m.title}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="secondary"
          disabled={busy || scope === "all" || targets.length === 0}
          title={scope === "all" ? "Pick one mission to benchmark" : undefined}
          onClick={() => void benchmark()}
        >
          {busy ? "Queuing…" : `Benchmark on ${targets.length} provider${targets.length === 1 ? "" : "s"}`}
        </button>
        <span className="small muted">
          {scope === "all"
            ? "Pick a mission to run it once on every available provider's default model."
            : `Runs "${missionTitle}" on ${targets.map((t) => `${PROVIDER_SHORT[t.provider]} ${t.model}`).join(", ") || "no available provider"}.`}
        </span>
      </div>
      {note && <p className="small">{note}</p>}
      {list.length === 0 ? (
        <p className="muted small">No finished runs here yet. Run a mission, or benchmark it, to fill this in.</p>
      ) : (
        <table className="compact compare">
          <thead>
            <tr>
              <th>Provider</th>
              <th>Model</th>
              <th className="num">Runs</th>
              <th className="num">Judge score</th>
              <th className="num">Goal met</th>
              <th className="num">Tool calls OK</th>
              <th className="num">Model latency</th>
              <th>Time per run</th>
              <th>Cost per run</th>
              <th className="num">Cost per goal met</th>
            </tr>
          </thead>
          <tbody>
            {list.map((r) => (
              <tr key={`${r.provider}-${r.model_plan}`}>
                <td>
                  <span className={`prov-badge ${r.provider}`}>{r.provider_name}</span>
                </td>
                <td>{r.model_name}</td>
                <td className="num">{r.runs}</td>
                <td className="num">{r.avg_eval_score == null ? "–" : r.avg_eval_score.toFixed(2)}</td>
                <td className="num">{pct(r.goal_met_rate)}</td>
                <td className="num" title={`${r.tool_calls} MCP tool calls`}>
                  {pct(r.tool_success_rate)}
                </td>
                <td className="num">{r.avg_llm_latency_ms == null ? "–" : secs(Math.round(r.avg_llm_latency_ms))}</td>
                <td>
                  {bar(r.avg_duration_s, maxDur, "#257de0")} {r.avg_duration_s == null ? "–" : `${r.avg_duration_s.toFixed(0)} s`}
                </td>
                <td>
                  {bar(r.avg_cost_usd, maxCost, "#f47230")} {usd(r.avg_cost_usd, 4)}
                </td>
                <td className="num">{usd(r.cost_per_goal_met_usd, 4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="small muted">
        Cost uses the list prices in config/business_metrics.toml. Bedrock bills through AWS, so check your AWS invoice
        rates; Ollama runs on your own hardware at $0 per token.
      </p>
    </Panel>
  );
}

// ---------------------------------------------------------------- graph
const NODES: Record<string, { x: number; y: number }> = {
  supervisor: { x: 110, y: 150 },
  developer: { x: 380, y: 60 },
  qa: { x: 380, y: 150 },
  devops: { x: 380, y: 240 },
  evaluator: { x: 650, y: 150 },
  mcp: { x: 650, y: 290 },
};
const NW = 150;
const NH = 52;

function AgentGraph({
  run,
  active,
  modelOf,
}: {
  run: AgentRunDetail;
  active: string[];
  modelOf: (a: string) => string;
}) {
  const count = (from: string, to: string) => run.edges.find((e) => e.from === from && e.to === to)?.count ?? 0;
  const retries = run.spans.filter((s) => s.kind === "eval" && s.status === "retry").length;
  const specialists = ["developer", "qa", "devops"];
  const on = (a: string) => a === "supervisor" || a === "evaluator" || a === "mcp" || active.includes(a);
  const mcpCalls = specialists.reduce((n, a) => n + count(a, "mcp"), 0);
  const toolCount = (run.spans.find((s) => s.name === "mcp connected")?.content?.tools ?? []).length;

  const edge = (from: string, to: string, label: string, opts: { dashed?: boolean; dim?: boolean } = {}) => {
    const a = NODES[from];
    const b = NODES[to];
    const x1 = a.x + (b.x > a.x ? NW / 2 : b.x < a.x ? -NW / 2 : 0);
    const x2 = b.x + (b.x > a.x ? -NW / 2 : b.x < a.x ? NW / 2 : 0);
    const y1 = a.y + (b.x === a.x ? (b.y > a.y ? NH / 2 : -NH / 2) : 0);
    const y2 = b.y + (b.x === a.x ? (b.y > a.y ? -NH / 2 : NH / 2) : 0);
    return (
      <g key={`${from}-${to}`} opacity={opts.dim ? 0.25 : 1}>
        <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#8a909a" strokeWidth={2} strokeDasharray={opts.dashed ? "5 4" : undefined} markerEnd="url(#arrow)" />
        {label && (
          <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 6} textAnchor="middle" className="edge-label">
            {label}
          </text>
        )}
      </g>
    );
  };

  return (
    <svg viewBox="0 0 800 330" className="agent-graph" role="img" aria-label="Agent communication graph">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="#8a909a" />
        </marker>
      </defs>
      {specialists.map((s) => edge("supervisor", s, count("supervisor", s) ? `${count("supervisor", s)} task${count("supervisor", s) > 1 ? "s" : ""}` : "", { dim: !on(s) }))}
      {specialists.map((s) => edge(s, "evaluator", count(s, "supervisor") ? `${count(s, "supervisor")} report${count(s, "supervisor") > 1 ? "s" : ""}` : "", { dim: !on(s) }))}
      {/* MCP calls: one bundled line from the specialists' column */}
      <g opacity={mcpCalls ? 1 : 0.3}>
        <path d={`M ${NODES.devops.x + NW / 2} ${NODES.devops.y + 10} L ${NODES.mcp.x - NW / 2} ${NODES.mcp.y}`} stroke="#8a909a" strokeWidth={2} fill="none" markerEnd="url(#arrow)" />
        <text x={(NODES.devops.x + NODES.mcp.x) / 2} y={NODES.mcp.y - 26} textAnchor="middle" className="edge-label">
          {mcpCalls} MCP call{mcpCalls === 1 ? "" : "s"}
        </text>
      </g>
      {/* evaluator → supervisor loop */}
      <path d={`M ${NODES.evaluator.x} ${NODES.evaluator.y - NH / 2} C ${NODES.evaluator.x} -10, ${NODES.supervisor.x} -10, ${NODES.supervisor.x} ${NODES.supervisor.y - NH / 2}`}
        stroke="#6a4ce2" strokeWidth={2} fill="none" strokeDasharray="6 4" markerEnd="url(#arrow)" />
      <text x={(NODES.evaluator.x + NODES.supervisor.x) / 2} y={22} textAnchor="middle" className="edge-label loop">
        reason again ×{retries}
      </text>
      {Object.entries(NODES).map(([id, p]) => {
        const color = id === "mcp" ? "#191919" : AGENT_COLOR[id];
        const sub = id === "mcp" ? `stdio${toolCount ? ` · ${toolCount} tools` : ""}` : modelOf(id);
        return (
          <g key={id} opacity={on(id) ? 1 : 0.3}>
            <rect x={p.x - NW / 2} y={p.y - NH / 2} width={NW} height={NH} rx={10} fill="#fff" stroke={color} strokeWidth={2} />
            <rect x={p.x - NW / 2} y={p.y - NH / 2} width={6} height={NH} rx={3} fill={color} />
            <text x={p.x + 3} y={p.y - 4} textAnchor="middle" className="node-label">
              {AGENT_NAME[id]}
            </text>
            <text x={p.x + 3} y={p.y + 13} textAnchor="middle" className="node-sub">
              {sub}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

// ---------------------------------------------------------------- eval loop
function EvalLoop({ evals }: { evals: AgentSpan[] }) {
  return (
    <div className="eval-loop">
      {evals.map((e) => {
        const c = e.content ?? {};
        return (
          <div key={e.seq} className={`eval-card ${e.status}`}>
            <div className="eval-head">
              <strong>Cycle {e.iteration}</strong>
              <span className={`pill ${e.status === "pass" ? "live" : "cancelled"}`}>
                {e.status === "pass" ? "goal met" : "reason again"}
              </span>
              <span className="eval-score">{typeof c.score === "number" ? c.score.toFixed(2) : "–"}</span>
              <span className="muted small">threshold {c.threshold}</span>
            </div>
            <table className="compact">
              <tbody>
                {(c.scores ?? []).map((s: { criterion: string; score: number; reason: string }) => (
                  <tr key={s.criterion}>
                    <td>{s.criterion}</td>
                    <td className="num">
                      <span className="score-bar" aria-hidden>
                        <i style={{ width: `${Math.round(s.score * 100)}%` }} />
                      </span>
                      {s.score.toFixed(2)}
                    </td>
                    <td className="muted small">{s.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {c.feedback && e.status !== "pass" && <p className="small">Feedback to supervisor: {c.feedback}</p>}
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------- waterfall
const KINDS: SpanKind[] = ["llm", "tool", "message", "eval", "node"];

function Waterfall({ spans }: { spans: AgentSpan[] }) {
  const [kinds, setKinds] = useState<SpanKind[]>(["llm", "tool", "message", "eval"]);
  const [open, setOpen] = useState<number | null>(null);
  const shown = useMemo(() => spans.filter((s) => kinds.includes(s.kind)), [spans, kinds]);
  const total = Math.max(1, ...spans.map((s) => s.started_ms + s.duration_ms));
  const toggle = (k: SpanKind) => setKinds((ks) => (ks.includes(k) ? ks.filter((x) => x !== k) : [...ks, k]));

  return (
    <>
      <div className="filter-row" role="group" aria-label="Span types">
        {KINDS.map((k) => (
          <label key={k} className={`chip ${kinds.includes(k) ? "on" : ""}`}>
            <input type="checkbox" checked={kinds.includes(k)} onChange={() => toggle(k)} />
            {KIND_LABEL[k]} ({spans.filter((s) => s.kind === k).length})
          </label>
        ))}
      </div>
      <div className="waterfall" role="table" aria-label="Run trace">
        <div className="wf-row wf-head" role="row">
          <span>#</span>
          <span>Cycle</span>
          <span>Agent</span>
          <span>Step</span>
          <span>Tokens in / out</span>
          <span>Cost</span>
          <span>Timeline</span>
        </div>
        {shown.map((s) => (
          <div key={s.seq} className="wf-item">
            <button className={`wf-row kind-${s.kind} ${s.status}`} role="row" aria-expanded={open === s.seq} onClick={() => setOpen(open === s.seq ? null : s.seq)}>
              <span className="muted">{s.seq}</span>
              <span>{s.iteration || "–"}</span>
              <span className="wf-agent">
                <i style={{ background: AGENT_COLOR[s.agent] ?? "#8a909a" }} />
                {AGENT_NAME[s.agent] ?? s.agent}
              </span>
              <span className="wf-step">
                <span className={`kind-badge ${s.kind}`}>{KIND_LABEL[s.kind]}</span> {stepLabel(s)}
              </span>
              <span className="num">{s.kind === "llm" ? `${tok(s.tokens_in)} / ${tok(s.tokens_out)}` : ""}</span>
              <span className="num">{s.kind === "llm" ? usd(s.cost_usd) : ""}</span>
              <span className="wf-bar" title={`${secs(s.started_ms)} +${secs(s.duration_ms)}`}>
                <i
                  style={{
                    left: `${(s.started_ms / total) * 100}%`,
                    width: `${Math.max(0.6, (s.duration_ms / total) * 100)}%`,
                    background: AGENT_COLOR[s.agent] ?? "#8a909a",
                  }}
                />
              </span>
            </button>
            {open === s.seq && <pre className="wf-detail">{JSON.stringify(s.content, null, 2)}</pre>}
          </div>
        ))}
      </div>
    </>
  );
}

function stepLabel(s: AgentSpan): string {
  switch (s.kind) {
    case "llm": {
      const calls = (s.content?.tool_calls ?? []) as { name: string }[];
      return `${s.name}${calls.length ? ` → wants ${calls.map((c) => c.name).join(", ")}` : ""}`;
    }
    case "tool":
      return `${s.name}(${Object.entries(s.content?.args ?? {})
        .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
        .join(", ")
        .slice(0, 80)}) · ${secs(s.duration_ms)}`;
    case "message":
      return `→ ${AGENT_NAME[s.target] ?? s.target}: ${String(s.content?.text ?? "").slice(0, 90)}`;
    case "eval":
      return `${s.name} · ${s.status === "pass" ? "goal met" : "send back"}`;
    default:
      return s.name;
  }
}

// Minimal Markdown for the agent's final answer: headings, bullets, **bold**, `code`, code blocks.
function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : part.startsWith("`") && part.endsWith("`") ? (
      <code key={i}>{part.slice(1, -1)}</code>
    ) : (
      part
    ),
  );
}

function Markdown({ text }: { text: string }) {
  const blocks = text.split(/```/);
  return (
    <div className="report">
      {blocks.map((block, bi) =>
        bi % 2 === 1 ? (
          <pre key={bi} className="wf-detail">{block.replace(/^\w*\n/, "")}</pre>
        ) : (
          block
            .split("\n")
            .filter((l) => l.trim() !== "")
            .map((line, li) => {
              const key = `${bi}-${li}`;
              const h = /^#{1,4}\s+(.*)/.exec(line);
              if (h) return <h4 key={key}>{inline(h[1])}</h4>;
              const li_ = /^\s*[-*]\s+(.*)/.exec(line);
              if (li_) return <div key={key} className="md-li">• {inline(li_[1])}</div>;
              return <p key={key}>{inline(line)}</p>;
            })
        ),
      )}
    </div>
  );
}
