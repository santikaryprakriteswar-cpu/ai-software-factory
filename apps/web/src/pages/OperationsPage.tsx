import { useEffect, useState } from "react";
import { ops } from "../api";
import { useAsync } from "../components/useAsync";
import { PageHeader, Panel, Stat, pct } from "../components/ui";

export function OperationsPage() {
  const [tick, setTick] = useState(0);
  const summary = useAsync(() => ops.summary(300), [tick]);
  const [latency, setLatency] = useState(800);
  const [errRate, setErrRate] = useState(0.2);

  useEffect(() => {
    const id = setInterval(() => setTick((t) => t + 1), 5000);
    return () => clearInterval(id);
  }, []);

  const s = summary.data;

  async function chaos(enabled: boolean) {
    await ops.setChaos({ enabled, latency_ms: enabled ? latency : 0, error_rate: enabled ? errRate : 0 });
    await summary.reload();
  }

  return (
    <section>
      <PageHeader title="Reliability (SRE)" sub="Live SLOs for the production API over the last 5 minutes. Refreshes every 5 seconds." />
      {summary.error && <p role="alert">Could not load health: {summary.error}</p>}
      {s && (
        <>
          <div className="hero-stats">
            <Stat label="Availability SLO (99.5%)" value={pct(1 - s.error_rate, 2)}
              tone={s.slo.availability_ok ? "good" : "bad"}
              sub={s.slo.availability_ok ? "within budget" : `burning ${s.slo.burn_rate}× budget`} />
            <Stat label="p95 latency (SLO 500 ms)" value={`${s.p95_ms} ms`}
              tone={s.slo.latency_ok ? "good" : "bad"} sub={`p50 ${s.p50_ms} ms`} />
            <Stat label="Throughput" value={`${s.rps} rps`} sub={`${s.requests} requests`} />
            <Stat label="Version" value={s.version}
              sub={`${s.environment} · up ${Math.round(s.uptime_s / 60)} min`} />
          </div>

          <div className={`chaos ${s.chaos.enabled ? "on" : ""}`}>
            <strong>Incident drill (chaos)</strong>{" "}
            {s.chaos.enabled
              ? `ACTIVE: +${s.chaos.latency_ms} ms, ${pct(s.chaos.error_rate, 0)} errors`
              : "off"}
            <div className="row">
              <label>Latency ms <input type="number" value={latency}
                onChange={(e) => setLatency(Number(e.target.value))} /></label>
              <label>Error rate <input type="number" step="0.05" min={0} max={1} value={errRate}
                onChange={(e) => setErrRate(Number(e.target.value))} /></label>
              <button onClick={() => chaos(true)}>Start drill</button>
              <button onClick={() => chaos(false)}>End drill</button>
            </div>
            <small>
              Then in VS Code ask Claude: <code>/incident-triage API error rate spiking</code>
            </small>
          </div>

          <Panel title="Routes" sub="Requests, server errors and latency per endpoint">
          <table className="compact">
            <thead>
              <tr><th>Route</th><th>Requests</th><th>5xx</th><th>p50 ms</th><th>p95 ms</th></tr>
            </thead>
            <tbody>
              {s.routes.map((r) => (
                <tr key={r.route}>
                  <td>{r.route}</td><td>{r.requests}</td>
                  <td className={r.errors ? "bad-text" : ""}>{r.errors}</td>
                  <td>{r.p50_ms}</td>
                  <td className={r.p95_ms > s.slo.p95_target_ms ? "bad-text" : ""}>{r.p95_ms}</td>
                </tr>
              ))}
              {s.routes.length === 0 && (
                <tr><td colSpan={5} className="muted">No requests in the last 5 minutes.</td></tr>
              )}
            </tbody>
          </table>
          </Panel>
        </>
      )}
    </section>
  );
}
