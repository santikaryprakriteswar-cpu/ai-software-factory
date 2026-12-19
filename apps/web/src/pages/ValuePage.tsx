import { useState } from "react";
import { ops } from "../api";
import { useAsync } from "../components/useAsync";
import { CompareBars, SampleBanner, Stat, TierBadge, fmtUnit, usd } from "../components/ui";

const HEADLINE_KPIS = [
  "onboarding_cycle_days",
  "features_per_week",
  "cost_per_item_usd",
  "bug_turnaround_hours",
];

export function ValuePage() {
  const [engineers, setEngineers] = useState(8);
  const [rate, setRate] = useState(110);
  const [days, setDays] = useState(90);
  const [busy, setBusy] = useState(false);

  const outcomes = useAsync(
    () => ops.outcomes({ days, engineers, hourly_rate: rate }),
    [days, engineers, rate],
  );
  const value = useAsync(() => ops.value({ days: 30, hourly_rate: rate }), [rate]);

  async function sample(load: boolean) {
    setBusy(true);
    try {
      await (load ? ops.loadSample(days) : ops.clearSample());
      await Promise.all([outcomes.reload(), value.reload()]);
    } finally {
      setBusy(false);
    }
  }

  const o = outcomes.data;
  const v = value.data;
  const byKey = Object.fromEntries((o?.kpis ?? []).map((k) => [k.kpi, k]));
  const annualized = v ? v.net_value_usd * 12 : 0;

  return (
    <section>
      <div className="title-row">
        <h2>Business value of AI-assisted engineering</h2>
        <div className="row">
          <button onClick={() => sample(true)} disabled={busy}>
            Load sample data
          </button>
          <button onClick={() => sample(false)} disabled={busy}>
            Clear sample
          </button>
        </div>
      </div>
      {(o?.contains_sample_data || v?.contains_sample_data) && <SampleBanner />}
      {(outcomes.error || value.error) && (
        <p role="alert">Could not load value data: {outcomes.error ?? value.error}</p>
      )}

      <div className="assumptions row">
        <label>
          Engineers{" "}
          <input type="number" min={1} value={engineers}
            onChange={(e) => setEngineers(Number(e.target.value) || 1)} />
        </label>
        <label>
          Loaded $/hour{" "}
          <input type="number" min={1} value={rate}
            onChange={(e) => setRate(Number(e.target.value) || 1)} />
        </label>
        <label>
          Window (days){" "}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[30, 60, 90, 180].map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        {o && <small>AI adoption: {new Date(o.adoption_date).toLocaleDateString()}</small>}
      </div>

      <h3>Headline outcomes (before vs. with AI)</h3>
      <div className="kpi-grid">
        {HEADLINE_KPIS.map((key) => {
          const k = byKey[key];
          if (!k) return null;
          return (
            <div key={key} className={`kpi ${k.improved ? "good" : k.improved === false ? "bad" : ""}`}>
              <div className="kpi-label">{k.label}</div>
              <div className="kpi-headline">{k.headline ?? "—"}</div>
              <CompareBars before={k.before} after={k.after} format={(n) => fmtUnit(n, k.unit)} />
            </div>
          );
        })}
      </div>

      <h3>ROI from Claude Code usage (last 30 days)</h3>
      {v && (
        <div className="stats">
          <Stat label="AI-assisted tasks" value={v.tasks_completed} />
          <Stat label="Engineering hours saved" value={v.hours_saved.toLocaleString()}
            sub={`≈ ${v.fte_equivalent} FTE`} />
          <Stat label="Net value / month" value={usd(v.net_value_usd)} tone="good"
            sub={`AI cost ${usd(v.ai_cost_usd)}`} />
          <Stat label="Annualized" value={usd(annualized)} tone="good" />
          <Stat label="ROI" value={v.roi_multiple ? `${v.roi_multiple}×` : "–"} />
        </div>
      )}
      {v && v.categories.length > 0 && (
        <table>
          <thead>
            <tr><th>Use case</th><th>Tasks</th><th>Hours saved</th><th>Value</th><th>Speed-up</th></tr>
          </thead>
          <tbody>
            {v.categories.map((c) => (
              <tr key={c.category}>
                <td>{c.category}</td>
                <td>{c.tasks}</td>
                <td>{c.hours_saved}</td>
                <td>{usd(c.value_usd)}</td>
                <td>{c.speedup ? `${c.speedup}×` : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {o && (
        <>
          <h3>
            DORA performance: <TierBadge tier={o.before.overall_tier} /> →{" "}
            <TierBadge tier={o.after.overall_tier} />
          </h3>
          <table>
            <thead>
              <tr><th>Metric</th><th>Before</th><th>With AI</th><th>Change</th><th>Tier now</th></tr>
            </thead>
            <tbody>
              {o.kpis.map((k) => (
                <tr key={k.kpi}>
                  <td>{k.label}</td>
                  <td>{k.before == null ? "–" : fmtUnit(k.before, k.unit)}</td>
                  <td>{k.after == null ? "–" : fmtUnit(k.after, k.unit)}</td>
                  <td className={k.improved ? "good-text" : k.improved === false ? "bad-text" : ""}>
                    {k.headline ?? "–"}
                  </td>
                  <td>
                    {k.kpi === "deployment_frequency_per_week" && <TierBadge tier={o.after.tiers.deployment_frequency} />}
                    {k.kpi === "lead_time_hours" && <TierBadge tier={o.after.tiers.lead_time} />}
                    {k.kpi === "change_fail_rate" && <TierBadge tier={o.after.tiers.change_fail_rate} />}
                    {k.kpi === "recovery_time_hours" && <TierBadge tier={o.after.tiers.recovery_time} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="footnote">
            DORA tiers per the 2024 Accelerate State of DevOps report. Overall tier = weakest of the
            four keys. Cost per item = team cost ({o.assumptions.engineers} engineers ×{" "}
            {usd(o.assumptions.hourly_rate_usd)}/h × {o.assumptions.hours_per_week} h/week) ÷ items
            delivered per week.
          </p>
        </>
      )}
    </section>
  );
}
