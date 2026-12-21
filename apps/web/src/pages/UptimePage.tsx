import { platform } from "../api";
import { LineTrend } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Loading, PageHeader, Panel, Stat } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range"];
export const nines = (v: number | null | undefined) => (v == null ? "–" : `${(v * 100).toFixed(v >= 0.9995 ? 3 : 2)}%`);
const mins = (m: number | null | undefined) => (m == null ? "–" : m >= 120 ? `${(m / 60).toFixed(1)} h` : `${Math.round(m)} min`);

export function UptimePage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => platform.uptime(params), [params.range]);
  const d = res.data;
  const met = d?.services.filter((s) => s.meets_slo).length ?? 0;
  const first = d?.months[0];
  const last = d?.months.at(-1);
  return (
    <section>
      <PageHeader
        title="Uptime: availability against the SLO"
        sub="Availability of every service against its SLO, the error budget each one has used, how fast incidents are detected and fixed, and live probes of the health endpoints."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load uptime: {res.error}</p>}
      {!d && !res.error && <Loading what="uptime" />}
      {d && (
        <>
          <div className="hero-stats">
            <Stat
              label="Customer-facing availability"
              value={<span data-testid="availability">{nines(d.availability)}</span>}
              sub={`SLO ${nines(d.slo)} · internal services ${nines(d.slo_internal)}`}
              tone={d.availability != null && d.availability >= d.slo ? "good" : undefined}
            />
            <Stat label="Services meeting their SLO" value={`${met} of ${d.services.length}`} sub="selected range" />
            <Stat
              label="Monthly availability"
              value={nines(last?.availability)}
              sub={`${last?.label} · from ${nines(first?.availability)} in ${first?.label}`}
            />
            <Stat
              label="Time to detect (median)"
              value={mins(last?.mttd_minutes)}
              sub={`deploy → incident opened · from ${mins(first?.mttd_minutes)} in ${first?.label}`}
            />
          </div>

          <Panel title="Availability by month" sub="Customer-facing services, average. Lower is better.">
            <div className="grid-2 multiples">
              <div>
                <h4>User-impact minutes per month</h4>
                <LineTrend
                  label="User-impact minutes by month"
                  points={d.months.map((m) => ({ label: m.label, value: m.availability == null ? null : (1 - m.availability) * 43_800, dim: !m.in_range }))}
                  baseline={(1 - d.slo) * 43_800}
                  format={(n) => `${Math.round(n)}`}
                  invert
                />
                <p className="muted small">Dashed line: what the {nines(d.slo)} SLO allows ({Math.round((1 - d.slo) * 43_800)} min a month).</p>
              </div>
              <div>
                <h4>Time to detect</h4>
                <LineTrend
                  label="Time to detect by month"
                  points={d.months.map((m) => ({ label: m.label, value: m.mttd_minutes, dim: !m.in_range }))}
                  baseline={first?.mttd_minutes}
                  format={(n) => `${Math.round(n)} min`}
                  invert
                />
              </div>
            </div>
          </Panel>

          <Panel title="Services and error budgets" sub="Error budget = the minutes of user impact the SLO allows in the range. Impact = minutes an incident was open × the share of users its severity affects.">
            <table className="compact" aria-label="Services">
              <thead>
                <tr>
                  <th>Service</th>
                  <th>Team</th>
                  <th className="num">SLO</th>
                  <th className="num">Availability</th>
                  <th className="num">Error budget used</th>
                  <th className="num">Incidents</th>
                  <th className="num">Time to detect</th>
                  <th className="num">Time to restore</th>
                  <th className="num">Between failures</th>
                </tr>
              </thead>
              <tbody>
                {d.services.map((s) => (
                  <tr key={s.service}>
                    <td><code>{s.service}</code>{!s.customer_facing && <span className="muted small"> internal</span>}</td>
                    <td>{s.team}</td>
                    <td className="num">{nines(s.slo)}</td>
                    <td className="num"><strong className={s.meets_slo ? "good-text" : "bad-text"}>{nines(s.availability)}</strong></td>
                    <td className="num">
                      <div className="budget">
                        <span className={`budget-bar ${s.budget_used != null && s.budget_used > 1 ? "over" : ""}`} style={{ width: `${Math.min((s.budget_used ?? 0) * 100, 100)}%` }} />
                      </div>
                      {s.budget_used == null ? "–" : `${Math.round(s.budget_used * 100)}%`}
                    </td>
                    <td className="num">{s.incidents}</td>
                    <td className="num">{mins(s.mttd_minutes)}</td>
                    <td className="num">{s.mttr_hours == null ? "–" : `${s.mttr_hours.toFixed(1)} h`}</td>
                    <td className="num">{s.mtbf_days == null ? "–" : `${s.mtbf_days} d`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">Source: {d.source}</p>
          </Panel>

          <div className="grid-2">
            <Panel title="Live probes" sub="Checked from the API when this page loaded.">
              <table className="compact" aria-label="Live probes">
                <thead>
                  <tr>
                    <th>Check</th>
                    <th>Result</th>
                    <th className="num">Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {d.probes.map((p) => (
                    <tr key={p.url}>
                      <td>{p.name}<div className="muted small"><code>{p.url}</code></div></td>
                      <td><span className={`pill ${p.up ? "ok" : "warn"}`}>{p.up ? `up · ${p.status_code}` : `down${p.error ? ` · ${p.error}` : ""}`}</span></td>
                      <td className="num">{p.latency_ms.toFixed(0)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <Panel title="Recent incidents" sub="Newest first, in the selected range.">
              <table className="compact" aria-label="Recent incidents">
                <thead>
                  <tr>
                    <th>Opened</th>
                    <th>Service</th>
                    <th>Severity</th>
                    <th className="num">Open</th>
                    <th className="num">User impact</th>
                  </tr>
                </thead>
                <tbody>
                  {d.recent.map((i) => (
                    <tr key={i.id}>
                      <td className="nowrap">{new Date(i.opened_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })}</td>
                      <td><code>{i.service}</code></td>
                      <td>{i.severity}</td>
                      <td className="num">{i.hours_open.toFixed(1)} h</td>
                      <td className="num">{mins(i.impact_minutes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>
        </>
      )}
    </section>
  );
}
