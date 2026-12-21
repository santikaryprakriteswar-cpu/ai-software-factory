import { useState } from "react";
import { platform, type TraceDetail } from "../api";
import { LineTrend } from "../components/charts";
import { Loading, PageHeader, Panel, Stat, pct } from "../components/ui";
import { useAsync } from "../components/useAsync";

const SIGNALS = ["logs", "metrics", "traces", "slo", "alerts", "runbook"] as const;
const SIGNAL_NAMES: Record<(typeof SIGNALS)[number], string> = {
  logs: "Logs",
  metrics: "Metrics",
  traces: "Traces",
  slo: "SLO",
  alerts: "Alerts",
  runbook: "Runbook",
};
const ms = (n: number | null | undefined) => (n == null ? "–" : n >= 1000 ? `${(n / 1000).toFixed(2)} s` : `${n.toFixed(1)} ms`);

function Waterfall({ t }: { t: TraceDetail }) {
  const total = Math.max(t.duration_ms, 0.001);
  return (
    <div className="waterfall" role="list" aria-label="Trace spans">
      {t.spans.map((s) => (
        <div key={s.span_id} role="listitem" className="wf-row">
          <span className="wf-name" style={{ paddingLeft: `${s.depth * 14}px` }} title={JSON.stringify(s.attributes)}>
            {s.name}
          </span>
          <span className="wf-track">
            <span
              className={`wf-bar ${s.status === "error" ? "err" : ""} ${s.name.startsWith("chat ") ? "llm" : s.name.startsWith("execute_tool") ? "tool" : ""}`}
              style={{ left: `${(s.offset_ms / total) * 100}%`, width: `${Math.max((s.duration_ms / total) * 100, 0.6)}%` }}
            />
          </span>
          <span className="wf-ms num">{ms(s.duration_ms)}</span>
        </div>
      ))}
    </div>
  );
}

export function ObservabilityPage() {
  const res = useAsync(() => platform.observability(), []);
  const d = res.data;
  const [traceId, setTraceId] = useState<string | null>(null);
  const tr = useAsync(() => (traceId ? platform.trace(traceId) : Promise.resolve(null)), [traceId]);
  const covered = d ? d.coverage.filter((c) => c.traces).length : 0;
  return (
    <section>
      <PageHeader
        title="Observability: OpenTelemetry, Prometheus and Grafana"
        sub="OpenTelemetry traces every API request, database query, outbound call and agent step; Prometheus stores the metrics and SLO alerts; Grafana shows the dashboards. Export goes to Jaeger, Azure Monitor (Application Insights) or any OTLP backend by configuration."
      />
      {res.error && <p role="alert">Could not load observability: {res.error}</p>}
      {!d && !res.error && <Loading what="observability" />}
      {d && (
        <>
          <div className="hero-stats">
            <Stat
              label="p95 latency (15 min)"
              value={<span data-testid="p95">{ms(d.signals.p95_ms)}</span>}
              sub={`${d.signals.requests} requests · ${pct(d.signals.error_rate, 2)} errors`}
            />
            <Stat label="Traces in view" value={d.traces.length} sub={`${d.otel.buffered_spans} spans buffered · ${d.otel.service_name}`} />
            <Stat
              label="Services with tracing"
              value={`${covered} of ${d.coverage.length}`}
              sub="OpenTelemetry across the estate"
            />
            <Stat
              label="Time to detect (median)"
              value={d.mttd_now == null ? "–" : `${Math.round(d.mttd_now)} min`}
              sub={d.mttd_before == null ? "" : `from ${Math.round(d.mttd_before)} min in January`}
            />
          </div>

          <Panel title="The stack" sub="Checked live. Start the local stack with: docker compose --profile observability up -d">
            <table className="compact" aria-label="Observability stack">
              <thead>
                <tr>
                  <th>Component</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                {d.stack.map((s) => (
                  <tr key={s.name}>
                    <td>
                      <strong>{s.name}</strong>
                      {s.url && s.url.startsWith("http") && (
                        <div className="small">
                          <a href={s.url} target="_blank" rel="noreferrer">{s.url}</a>
                        </div>
                      )}
                    </td>
                    <td>{s.role}</td>
                    <td><span className={`pill ${s.up ? "ok" : "warn"}`}>{s.up ? "up" : "not running"}</span></td>
                    <td className="muted small">{s.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel title="Recent traces" sub="API requests and agent runs, newest first. Select one to see its spans.">
            {d.traces.length === 0 ? (
              <p className="muted" data-testid="no-traces">No traces yet. Open any other screen or run an agent mission, then reload this page.</p>
            ) : (
              <table className="compact" aria-label="Recent traces">
                <thead>
                  <tr>
                    <th>Trace</th>
                    <th>Type</th>
                    <th className="num">Duration</th>
                    <th className="num">Spans</th>
                    <th className="num">DB</th>
                    <th className="num">Model calls</th>
                    <th className="num">Tool calls</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {d.traces.map((t) => (
                    <tr key={t.trace_id} className={traceId === t.trace_id ? "selected" : ""}>
                      <td>
                        <button className="linklike" onClick={() => setTraceId(t.trace_id)}>{t.name}</button>
                        <div className="muted small"><code>{t.trace_id.slice(0, 16)}</code></div>
                      </td>
                      <td>{t.kind === "agent" ? "agent run" : "HTTP"}</td>
                      <td className="num">{ms(t.duration_ms)}</td>
                      <td className="num">{t.spans}</td>
                      <td className="num">{t.db_spans}</td>
                      <td className="num">{t.llm_spans}</td>
                      <td className="num">{t.tool_spans}</td>
                      <td><span className={`pill ${t.status === "ok" ? "ok" : "warn"}`}>{t.status}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {tr.data && (
              <div className="trace-detail">
                <h4>
                  Trace <code>{tr.data.trace_id}</code> · {ms(tr.data.duration_ms)}
                </h4>
                <Waterfall t={tr.data} />
              </div>
            )}
          </Panel>

          <div className="grid-2">
            <Panel title="Golden signals by route" sub="Last 15 minutes, from the structured request log.">
              <table className="compact" aria-label="Golden signals">
                <thead>
                  <tr>
                    <th>Route</th>
                    <th className="num">Requests</th>
                    <th className="num">Errors</th>
                    <th className="num">p50</th>
                    <th className="num">p95</th>
                  </tr>
                </thead>
                <tbody>
                  {d.signals.routes.map((r) => (
                    <tr key={r.route}>
                      <td><code>{r.route}</code></td>
                      <td className="num">{r.requests}</td>
                      <td className="num">{r.errors}</td>
                      <td className="num">{ms(r.p50_ms)}</td>
                      <td className="num">{ms(r.p95_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <Panel title="Detection got faster as coverage grew" sub="Median minutes from a bad deploy to the incident being opened.">
              <h4 className="small-title">Time to detect (median)</h4>
              <LineTrend
                label="Time to detect by month"
                points={d.months.map((m) => ({ label: m.label, value: m.mttd_minutes }))}
                baseline={d.mttd_before}
                format={(n) => `${Math.round(n)} min`}
                invert
              />
              <h4 className="small-title">Share of services with OpenTelemetry tracing</h4>
              <LineTrend
                label="Share of services with tracing by month"
                points={d.months.map((m) => ({ label: m.label, value: m.traces_cover }))}
                format={(n) => pct(n, 0)}
              />
            </Panel>
          </div>

          <Panel title="Telemetry coverage by service" sub="The EngineeringPulse API row is verified live; the others come from each team's confirmation.">
            <table className="compact" aria-label="Telemetry coverage">
              <thead>
                <tr>
                  <th>Service</th>
                  {SIGNALS.map((s) => (
                    <th key={s}>{SIGNAL_NAMES[s]}</th>
                  ))}
                  <th className="num">Coverage</th>
                </tr>
              </thead>
              <tbody>
                {d.coverage.map((c) => (
                  <tr key={c.service}>
                    <td><code>{c.service}</code>{c.verified && <span className="pill ok small-pill">verified</span>}</td>
                    {SIGNALS.map((s) => (
                      <td key={s} className={c[s] ? "good-text" : "bad-text"} aria-label={`${SIGNAL_NAMES[s]} ${c[s] ? "yes" : "no"}`}>
                        {c[s] ? "✓" : "✗"}
                      </td>
                    ))}
                    <td className="num">{pct(c.score, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </>
      )}
    </section>
  );
}
