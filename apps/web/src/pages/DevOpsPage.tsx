import { ops, type Tier } from "../api";
import { useAsync } from "../components/useAsync";
import { Stat, TierBadge, pct } from "../components/ui";

const hrs = (h: number | null) => (h == null ? "–" : h >= 48 ? `${(h / 24).toFixed(1)} d` : `${h.toFixed(1)} h`);

export function DevOpsPage() {
  const dora = useAsync(() => ops.dora(30));
  const pipes = useAsync(() => ops.devops());
  const d = dora.data;
  const p = pipes.data;

  return (
    <section>
      <h2>DevOps: delivery performance (last 30 days)</h2>
      {dora.error && <p role="alert">Could not load DORA metrics: {dora.error}</p>}
      {d && (
        <>
          <div className="stats">
            <Stat label="Deployment frequency" value={`${d.deployment_frequency_per_week}/wk`}
              sub={<TierBadge tier={d.tiers.deployment_frequency} />} />
            <Stat label="Change lead time" value={hrs(d.lead_time_hours)}
              sub={<TierBadge tier={d.tiers.lead_time} />} />
            <Stat label="Change fail rate" value={pct(d.change_fail_rate)}
              sub={<TierBadge tier={d.tiers.change_fail_rate} />} />
            <Stat label="Recovery time" value={hrs(d.recovery_time_hours)}
              sub={<TierBadge tier={d.tiers.recovery_time} />} />
            <Stat label="Rework rate" value={pct(d.deployment_rework_rate)} sub="2024 5th metric" />
            <Stat label="Overall DORA tier" value={<TierBadge tier={d.overall_tier} />}
              sub={`${d.deployments} deploys · ${d.incidents} incidents`} />
          </div>
          <details>
            <summary>DORA 2024 benchmarks</summary>
            <table>
              <thead>
                <tr><th>Tier</th><th>Lead time</th><th>Deploy frequency</th><th>Change fail</th><th>Recovery</th></tr>
              </thead>
              <tbody>
                {(Object.entries(d.benchmarks) as [Tier, Record<string, string>][]).map(([t, b]) => (
                  <tr key={t}>
                    <td><TierBadge tier={t} /></td>
                    <td>{b.lead_time}</td><td>{b.deploy_freq}</td>
                    <td>{b.change_fail_rate}</td><td>{b.recovery}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}

      <h3>Pipelines (GitHub Actions)</h3>
      {pipes.error && <p role="alert">Could not load pipelines: {pipes.error}</p>}
      {p && !p.configured && <p className="muted">{p.message}</p>}
      {p?.error && <p role="alert">{p.error}</p>}
      {p?.metrics && (
        <div className="stats">
          <Stat label="Pipeline runs" value={p.metrics.runs} />
          <Stat label="Success rate" value={pct(p.metrics.success_rate)} />
          <Stat label="Median duration" value={`${p.metrics.median_duration_min ?? "–"} min`} />
        </div>
      )}
      {p && p.runs.length > 0 && (
        <table>
          <thead>
            <tr><th>Workflow</th><th>Branch</th><th>Commit</th><th>Actor</th><th>Result</th></tr>
          </thead>
          <tbody>
            {p.runs.map((r) => (
              <tr key={r.id}>
                <td><a href={r.url} target="_blank" rel="noreferrer">{r.workflow}</a></td>
                <td>{r.branch}</td>
                <td>{r.commit}</td>
                <td>{r.actor}</td>
                <td className={r.conclusion === "success" ? "good-text" : r.conclusion ? "bad-text" : ""}>
                  {r.conclusion ?? r.status}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
