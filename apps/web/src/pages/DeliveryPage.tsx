import { useState } from "react";
import { ops, type DeliveryMonth, type Tier } from "../api";
import { LineTrend } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Loading, PageHeader, Panel, Stat, TierBadge, fmtKpi, pct } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "team"];
const hrs = (h: number) => (h >= 48 ? `${(h / 24).toFixed(1)} d` : `${h.toFixed(0)} h`);

const SMALL: { key: keyof DeliveryMonth; label: string; fmt: (n: number) => string; invert?: boolean }[] = [
  { key: "deployment_frequency_per_week", label: "Deploys per week", fmt: (n) => n.toFixed(1) },
  { key: "lead_time_hours", label: "Change lead time", fmt: hrs, invert: true },
  { key: "change_fail_rate", label: "Change fail rate", fmt: (n) => pct(n, 0), invert: true },
  { key: "recovery_time_hours", label: "Recovery time", fmt: hrs, invert: true },
];

export function DeliveryPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => ops.delivery(params), [params.range, params.team]);
  const d = res.data;
  const baseOf: Record<string, number | null> = d
    ? {
        deployment_frequency_per_week: d.baseline.deployment_frequency_per_week,
        lead_time_hours: d.baseline.lead_time_hours,
        change_fail_rate: d.baseline.change_fail_rate,
        recovery_time_hours: d.baseline.recovery_time_hours,
      }
    : {};

  return (
    <section>
      <PageHeader
        title="Delivery performance (DORA)"
        sub="Deploys from CI, incidents from on-call, work items from Jira. Benchmarked against the DORA performance clusters."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load delivery metrics: {res.error}</p>}
      {!d && !res.error && <Loading what="delivery metrics" />}
      {d && (
        <>
          <div className="hero-stats">
            <Stat label="DORA tier" value={<><TierBadge tier={d.baseline.overall_tier} /> → <TierBadge tier={d.current.overall_tier} /></>}
              sub="January baseline → selected range" />
            <Stat label="Deploys per week" value={d.current.deployment_frequency_per_week.toFixed(1)}
              sub={<><TierBadge tier={d.current.tiers.deployment_frequency as Tier} /> from {d.baseline.deployment_frequency_per_week.toFixed(1)}</>} />
            <Stat label="Change lead time" value={d.current.lead_time_hours == null ? "–" : hrs(d.current.lead_time_hours)}
              sub={<><TierBadge tier={d.current.tiers.lead_time as Tier} /> from {d.baseline.lead_time_hours == null ? "–" : hrs(d.baseline.lead_time_hours)}</>} />
            <Stat label="Change fail rate" value={pct(d.current.change_fail_rate, 1)}
              sub={<><TierBadge tier={d.current.tiers.change_fail_rate as Tier} /> from {pct(d.baseline.change_fail_rate, 1)}</>} />
            <Stat label="Recovery time" value={d.current.recovery_time_hours == null ? "–" : hrs(d.current.recovery_time_hours)}
              sub={<><TierBadge tier={d.current.tiers.recovery_time as Tier} /> from {d.baseline.recovery_time_hours == null ? "–" : hrs(d.baseline.recovery_time_hours)}</>} />
          </div>

          <Panel title="The four keys, month by month" sub="Dashed line = January baseline. Instability rose first, then fell once guardrails landed in March.">
            <div className="grid-4">
              {SMALL.map((s) => (
                <div key={s.key}>
                  <div className="kpi-label">{s.label}</div>
                  <LineTrend
                    label={`${s.label} by month`}
                    points={d.months.map((m) => ({ label: m.label, value: m[s.key] as number | null, dim: !m.in_range }))}
                    baseline={baseOf[s.key] ?? null}
                    format={s.fmt}
                    invert={s.invert}
                  />
                </div>
              ))}
            </div>
          </Panel>

          <div className="grid-2">
            <Panel title="Flow and business outcomes" sub={`${d.team ?? "All teams"}: selected range vs January baseline`}>
              <table className="compact">
                <thead>
                  <tr>
                    <th>Outcome</th>
                    <th>Baseline</th>
                    <th>Now</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {d.kpis.map((k) => (
                    <tr key={k.kpi}>
                      <td>{k.label}</td>
                      <td>{k.before == null ? "–" : fmtKpi(k.before, k.unit)}</td>
                      <td>{k.after == null ? "–" : fmtKpi(k.after, k.unit)}</td>
                      <td className={k.improved ? "good-text" : k.improved === false ? "bad-text" : ""}>{k.headline ?? "–"}</td>
                    </tr>
                  ))}
                  <tr>
                    <td>Work items with an AI-assisted PR</td>
                    <td>{pct(d.baseline.ai_assisted_share, 0)}</td>
                    <td>{pct(d.current.ai_assisted_share, 0)}</td>
                    <td />
                  </tr>
                </tbody>
              </table>
            </Panel>
            <Panel title="DORA performance clusters" sub="2024 Accelerate State of DevOps">
              <table className="compact">
                <thead>
                  <tr>
                    <th>Tier</th>
                    <th>Lead time</th>
                    <th>Deploys</th>
                    <th>Fail rate</th>
                    <th>Recovery</th>
                  </tr>
                </thead>
                <tbody>
                  {(Object.entries(d.benchmarks) as [Tier, Record<string, string>][]).map(([t, b]) => (
                    <tr key={t} className={d.current.overall_tier === t ? "selected" : ""}>
                      <td><TierBadge tier={t} /></td>
                      <td>{b.lead_time}</td>
                      <td>{b.deploy_freq}</td>
                      <td>{b.change_fail_rate}</td>
                      <td>{b.recovery}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>
        </>
      )}

      <LiveGitHub />
    </section>
  );
}

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

/** The four keys computed live from the connected GitHub repository (read-only). */
function LiveGitHub() {
  const [days, setDays] = useState(30);
  const [nonce, setNonce] = useState(0);
  const pipes = useAsync(() => ops.devops({ days, fresh: nonce > 0 }), [days, nonce]);
  const p = pipes.data;
  const g = p?.dora;
  return (
    <Panel
      title={p?.repository ? `Live from GitHub: ${p.repository}` : "Live from GitHub"}
      sub={
        g
          ? `Deployments = successful "${g.workflow}" runs on ${g.branch}. Lead time from each PR's first commit. Failed change = undone by a later revert, hotfix or rollback. Recovery = issues labelled "${g.incident_label}". As of ${when(g.as_of)}.`
          : "The four keys computed straight from the connected repository's Actions runs, pull requests and incident issues."
      }
    >
      <div className="filter-bar">
        <label className="filter">
          <span>Window</span>
          <select aria-label="GitHub window" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </label>
        <button type="button" onClick={() => setNonce((n) => n + 1)} disabled={pipes.loading}>
          Refresh from GitHub
        </button>
      </div>
      {pipes.error && <p role="alert">Could not load GitHub data: {pipes.error}</p>}
      {!p && !pipes.error && <Loading what="GitHub data" />}
      {p && !p.configured && (
        <p className="muted">
          {p.message} Use a read-only fine-grained token (Actions, Contents, Pull requests, Issues). Steps: docs/WINDOWS_SETUP.md, step 14.
        </p>
      )}
      {p?.error && <p role="alert" className="banner bad">{p.error}</p>}
      {g && (
        <>
          <div className="hero-stats" data-testid="live-dora">
            <Stat label="DORA tier (live)" value={<TierBadge tier={g.overall_tier} />} sub="weakest of the four keys" />
            <Stat label="Deploys per week" value={g.deployment_frequency_per_week.toFixed(1)}
              sub={<><TierBadge tier={g.tiers.deployment_frequency as Tier} /> {g.deployments} in {g.days} days</>} />
            <Stat label="Change lead time" value={g.lead_time_hours == null ? "–" : hrs(g.lead_time_hours)}
              sub={<><TierBadge tier={g.tiers.lead_time as Tier} /> median, first commit → deployed</>} />
            <Stat label="Change fail rate" value={pct(g.change_fail_rate, 1)}
              sub={<><TierBadge tier={g.tiers.change_fail_rate as Tier} /> rework {pct(g.deployment_rework_rate, 0)}</>} />
            <Stat label="Recovery time" value={g.recovery_time_hours == null ? "–" : hrs(g.recovery_time_hours)}
              sub={<><TierBadge tier={g.tiers.recovery_time as Tier} /> {g.incidents} incidents, {g.open_incidents} open</>} />
          </div>
          {g.deploys.length > 0 && (
            <table className="compact" aria-label="Deployments from GitHub">
              <thead>
                <tr>
                  <th>Deployed</th>
                  <th>Change</th>
                  <th>Lead time</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {g.deploys.slice(0, 15).map((d) => (
                  <tr key={d.run_id}>
                    <td><a href={d.url} target="_blank" rel="noreferrer">{when(d.deployed_at)}</a></td>
                    <td>
                      <code>{d.sha.slice(0, 7)}</code> {d.message}
                      {d.pr && <> · <a href={d.pr.url} target="_blank" rel="noreferrer">PR #{d.pr.number}</a></>}
                    </td>
                    <td>{d.lead_time_hours == null ? "–" : hrs(d.lead_time_hours)}</td>
                    <td className={d.failed ? "bad-text" : d.remediation ? "" : "good-text"} title={d.failed_because}>
                      {d.failed ? "Failed change" : d.remediation ? "Remediation (rework)" : "Healthy"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {g.incident_list.length > 0 && (
            <table className="compact" aria-label="Incidents from GitHub">
              <thead>
                <tr>
                  <th>Incident</th>
                  <th>Opened</th>
                  <th>Recovered in</th>
                </tr>
              </thead>
              <tbody>
                {g.incident_list.map((i) => (
                  <tr key={i.number}>
                    <td><a href={i.url} target="_blank" rel="noreferrer">#{i.number}</a> {i.title}</td>
                    <td>{when(i.opened_at)}</td>
                    <td className={i.hours == null ? "bad-text" : ""}>{i.hours == null ? "still open" : hrs(i.hours)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {p?.metrics && (
        <div className="hero-stats">
          <Stat label="Pipeline runs" value={p.metrics.runs} />
          <Stat label="Pipeline success rate" value={pct(p.metrics.success_rate)} />
          <Stat label="Median duration" value={`${p.metrics.median_duration_min ?? "–"} min`} />
        </div>
      )}
      {p && p.runs.length > 0 && (
        <table className="compact" aria-label="Pipeline runs">
          <thead>
            <tr>
              <th>Workflow</th>
              <th>Branch</th>
              <th>Commit</th>
              <th>Actor</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {p.runs.map((r) => (
              <tr key={r.id}>
                <td><a href={r.url} target="_blank" rel="noreferrer">{r.workflow}</a></td>
                <td>{r.branch}</td>
                <td>{r.commit}</td>
                <td>{r.actor}</td>
                <td className={r.conclusion === "success" ? "good-text" : r.conclusion ? "bad-text" : ""}>{r.conclusion ?? r.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
