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
  const pipes = useAsync(() => ops.devops());
  const d = res.data;
  const p = pipes.data;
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

      <Panel title="Pipelines (GitHub Actions)" sub="Live runs from the connected repository">
        {pipes.error && <p role="alert">Could not load pipelines: {pipes.error}</p>}
        {p && !p.configured && <p className="muted">{p.message}</p>}
        {p?.error && <p role="alert">{p.error}</p>}
        {p?.metrics && (
          <div className="hero-stats">
            <Stat label="Pipeline runs" value={p.metrics.runs} />
            <Stat label="Success rate" value={pct(p.metrics.success_rate)} />
            <Stat label="Median duration" value={`${p.metrics.median_duration_min ?? "–"} min`} />
          </div>
        )}
        {p && p.runs.length > 0 && (
          <table className="compact">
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
    </section>
  );
}
