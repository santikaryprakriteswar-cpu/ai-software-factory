import { useState } from "react";
import { governance, type AuditKind, type ControlStatus } from "../api";
import { Loading, PageHeader, Panel, Stat } from "../components/ui";
import { useAsync } from "../components/useAsync";

const CONTROL: Record<ControlStatus, [string, string]> = {
  pass: ["ok", "Pass"],
  attention: ["warn", "Needs attention"],
  declared: ["", "Policy (attested)"],
};
const MODEL_STATUS: Record<string, string> = { approved: "ok", pilot: "", blocked: "warn" };
const KINDS: { id: "" | AuditKind; name: string }[] = [
  { id: "", name: "All events" },
  { id: "agent", name: "Agent runs" },
  { id: "tool", name: "MCP tool calls" },
  { id: "eval", name: "Evaluations" },
  { id: "system", name: "Other audited actions" },
];

const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "–";

function AuditLog() {
  const [kind, setKind] = useState<"" | AuditKind>("");
  const res = useAsync(() => governance.audit(kind || undefined), [kind]);
  const events = res.data?.events ?? [];
  return (
    <Panel
      title="Audit log"
      sub="Every agent run, MCP tool call, evaluation and audited action, newest first. Built from the run, trace and eval tables, so nothing appears here that did not happen."
      actions={
        <label className="inline-select">
          Show{" "}
          <select aria-label="Audit events" value={kind} onChange={(e) => setKind(e.target.value as "" | AuditKind)}>
            {KINDS.map((k) => (
              <option key={k.id} value={k.id}>
                {k.name}
              </option>
            ))}
          </select>
        </label>
      }
    >
      {res.error && <p role="alert">Could not load the audit log: {res.error}</p>}
      {!res.data && !res.error && <Loading what="audit log" />}
      {res.data && events.length === 0 && (
        <p className="muted" data-testid="audit-empty">
          Nothing recorded yet. Agent runs on Agent Trace and evaluations on Evaluation appear here as soon as they start.
        </p>
      )}
      {events.length > 0 && (
        <table className="compact" aria-label="Audit log">
          <thead>
            <tr>
              <th>When</th>
              <th>Actor</th>
              <th>Action</th>
              <th>Target</th>
              <th>Detail</th>
              <th>Result</th>
              <th>Ref</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e, i) => (
              <tr key={`${e.ref}-${e.action}-${i}`}>
                <td className="nowrap">{when(e.at)}</td>
                <td>{e.actor}</td>
                <td>{e.action}</td>
                <td><code>{e.target}</code></td>
                <td className="muted detail">{e.detail}</td>
                <td><span className={`pill ${e.status === "ok" ? "ok" : "warn"}`}>{e.status === "ok" ? "ok" : e.status}</span></td>
                <td className="muted nowrap">{e.ref}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

export function GovernancePage() {
  const res = useAsync(() => governance.overview(), []);
  const d = res.data;
  return (
    <section>
      <PageHeader
        title="AI governance: owners, controls and audit trail"
        sub="Every agent, model, MCP tool and Claude Code skill in the delivery pipeline, the person accountable for it, the controls that keep it safe (checked against the repository when this page loads), and what each one actually did."
      />
      {res.error && <p role="alert">Could not load AI governance: {res.error}</p>}
      {!d && !res.error && <Loading what="AI governance" />}
      {d && (
        <>
          <div className="hero-stats">
            <Stat
              label="Controls passing"
              value={<span data-testid="controls-pass">{`${d.summary.controls_pass} of ${d.summary.controls}`}</span>}
              sub={`checked ${when(d.checked_at)}`}
              tone={d.summary.controls_pass === d.summary.controls ? "good" : undefined}
            />
            <Stat
              label="Agents"
              value={d.summary.agents}
              sub={`${d.agents.filter((a) => a.writes.length).length} can change code or records`}
            />
            <Stat
              label="Models approved for delivery"
              value={<span data-testid="approved">{d.summary.approved_models}</span>}
              sub={`of ${d.summary.models} in the inventory · the rest are pilot only`}
            />
            <Stat
              label="MCP tools"
              value={d.summary.tools}
              sub={`${d.summary.write_tools} write records; none is given to an agent`}
            />
          </div>

          <Panel title="Controls" sub="Pass = verified in code or data right now. Needs attention = a gap the page found. Policy = a rule that people attest to.">
            <table className="compact" aria-label="Controls">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Control</th>
                  <th>Status</th>
                  <th>Evidence</th>
                  <th>Where</th>
                </tr>
              </thead>
              <tbody>
                {d.controls.map((c) => (
                  <tr key={c.id}>
                    <td className="nowrap">{c.id}</td>
                    <td>{c.control}</td>
                    <td className="nowrap"><span className={`pill ${CONTROL[c.status][0]}`}>{CONTROL[c.status][1]}</span></td>
                    <td className="muted">{c.evidence}</td>
                    <td><code>{c.where}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel title="Agents" sub="The LangGraph software factory. Each agent has an owner, a fixed tool list and a default model.">
            <table className="compact" aria-label="Agent inventory">
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Owner</th>
                  <th>What it may do</th>
                  <th>MCP tools</th>
                  <th>Default model</th>
                  <th className="num">Model calls</th>
                  <th className="num">Tool calls</th>
                </tr>
              </thead>
              <tbody>
                {d.agents.map((a) => (
                  <tr key={a.id}>
                    <td><strong>{a.id}</strong><div className="muted small">{a.role}</div></td>
                    <td>{a.owner}</td>
                    <td>{a.autonomy}</td>
                    <td className="small">{a.tools.length ? a.tools.join(", ") : "none"}</td>
                    <td><code>{a.default_model}</code></td>
                    <td className="num">{a.llm_calls}</td>
                    <td className="num">{a.tool_calls}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel
            title="Model registry"
            sub={`Approved models may run in the delivery pipeline; pilot models run benchmarks and evaluations only. Reviewed every ${d.review_cycle_days} days. Usage and evaluation coverage come from real runs.`}
          >
            <table className="compact" aria-label="Model registry">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Provider</th>
                  <th>Status</th>
                  <th>Data it may see</th>
                  <th className="num">Golden datasets</th>
                  <th className="num">Mean F1</th>
                  <th className="num">Agent runs</th>
                  <th>Review due</th>
                </tr>
              </thead>
              <tbody>
                {d.models.map((m) => (
                  <tr key={`${m.provider}-${m.model}`}>
                    <td><strong>{m.name}</strong><div className="muted small">{m.vendor} · <code>{m.runtime_id ?? m.model}</code></div></td>
                    <td>{m.provider_name}</td>
                    <td><span className={`pill ${MODEL_STATUS[m.status] ?? ""}`}>{m.status}</span></td>
                    <td className="small">{m.data_allowed}</td>
                    <td className="num">{`${m.eval_datasets} / ${m.eval_total}`}</td>
                    <td className="num">{m.eval_mean_f1 == null ? "–" : m.eval_mean_f1.toFixed(2)}</td>
                    <td className="num">{m.agent_runs}</td>
                    <td className={`nowrap ${m.review_overdue ? "bad-text" : ""}`}>{m.review_due ?? "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {d.mix_runs > 0 && <p className="muted small">Plus {d.mix_runs} run(s) on the recommended mix (Opus plans, Sonnet works and judges).</p>}
            <p className="muted small">Owner for every model: {d.models[0]?.owner}</p>
          </Panel>

          <div className="grid-2">
            <Panel title="MCP tools" sub="What agents can reach through the EngineeringPulse MCP server.">
              <table className="compact" aria-label="MCP tools">
                <thead>
                  <tr>
                    <th>Tool</th>
                    <th>Effect</th>
                    <th>Scope</th>
                    <th>Agents</th>
                  </tr>
                </thead>
                <tbody>
                  {d.tools.map((t) => (
                    <tr key={t.tool}>
                      <td><code>{t.tool}</code></td>
                      <td><span className={`pill ${t.effect === "write" ? "warn" : t.effect === "read" ? "ok" : ""}`}>{t.effect}</span></td>
                      <td className="small">{t.scope}</td>
                      <td className="small">{t.agents.length ? t.agents.join(", ") : "none"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <Panel title="Claude Code skills" sub={`Team skills every engineer runs. Owner: ${d.skills[0]?.owner ?? "–"}.`}>
              <table className="compact" aria-label="Claude Code skills">
                <thead>
                  <tr>
                    <th>Skill</th>
                    <th>Category</th>
                    <th className="num">Manual</th>
                    <th className="num">With Claude</th>
                  </tr>
                </thead>
                <tbody>
                  {d.skills.map((s) => (
                    <tr key={s.skill}>
                      <td><code>{s.skill}</code></td>
                      <td>{s.category}</td>
                      <td className="num">{s.manual_min} min</td>
                      <td className="num">{s.assisted_min} min</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>

          <AuditLog />
        </>
      )}
    </section>
  );
}
