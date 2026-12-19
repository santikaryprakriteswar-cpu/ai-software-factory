import { insights } from "../api";
import { JCurve } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { KpiTile, Loading, PageHeader, Panel, TierBadge, fmtKpi, monthName, pct, usdShort } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "region"];

export function OverviewPage() {
  const { filters, meta } = useFilters();
  const params = pick(filters, KEYS);
  const ov = useAsync(() => insights.overview(params), [params.range, params.region]);
  const o = ov.data;
  const brand = meta?.organization;

  return (
    <section>
      <PageHeader
        title="Executive overview"
        sub={`${brand?.company ?? "Cirventis"} Marketplace (B2B), Cirventis Doctor and ${brand?.b2c_brand ?? "HelixVM"} (B2C), with the engineering engine behind them.`}
      />
      <FilterBar keys={KEYS} />
      {ov.error && <p role="alert">Could not load overview: {ov.error}</p>}
      {!o && !ov.error && <Loading what="overview" />}
      {o && (
        <>
          <div className="value-chain" aria-label="Value chain">
            <div className="vc-step">
              <span className="vc-k">AI adoption</span>
              <b>{pct(o.ai.totals.adoption_latest, 0)}</b>
              <span className="muted">engineers weekly on Claude Code</span>
            </div>
            <span className="vc-arrow" aria-hidden>→</span>
            <div className="vc-step">
              <span className="vc-k">Engineering speed</span>
              <b>{o.delivery.kpis[1]?.headline ?? "–"}</b>
              <span className="muted">change lead time</span>
            </div>
            <span className="vc-arrow" aria-hidden>→</span>
            <div className="vc-step">
              <span className="vc-k">Partner go-live</span>
              <b>{fmtKpi(o.business[3].value, o.business[3].unit)}</b>
              <span className="muted">from {fmtKpi(o.business[3].baseline, o.business[3].unit)}</span>
            </div>
            <span className="vc-arrow" aria-hidden>→</span>
            <div className="vc-step">
              <span className="vc-k">Revenue / month</span>
              <b>{fmtKpi(o.business[0].value, "usd")}</b>
              <span className="muted">from {fmtKpi(o.business[0].baseline, "usd")}</span>
            </div>
          </div>

          <h3 className="section-title">Business outcomes</h3>
          <div className="kpi-grid">
            {o.business.map((k) => (
              <KpiTile key={k.id} k={k} />
            ))}
          </div>

          <div className="grid-2">
            <Panel
              title="AI investment J-curve"
              sub={`Payback in ${monthName(o.ai.payback_month)}; run-rate ${usdShort(o.ai.totals.run_rate_net_annual_usd)} net value per year.`}
            >
              <JCurve months={o.ai.months} milestones={[]} payback={o.ai.payback_month} format={usdShort} />
            </Panel>
            <Panel
              title={
                <>
                  Delivery performance <TierBadge tier={o.delivery.tier_before} /> → <TierBadge tier={o.delivery.tier_now} />
                </>
              }
              sub="DORA keys, selected range vs January baseline"
            >
              <table className="compact">
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th>Baseline</th>
                    <th>Now</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {o.delivery.kpis.map((k) => (
                    <tr key={k.kpi}>
                      <td>{k.label}</td>
                      <td>{k.before == null ? "–" : fmtKpi(k.before, k.unit)}</td>
                      <td>{k.after == null ? "–" : fmtKpi(k.after, k.unit)}</td>
                      <td className={k.improved ? "good-text" : k.improved === false ? "bad-text" : ""}>{k.headline ?? "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <dl className="facts inline">
                <dt>Partners live</dt>
                <dd>{o.partners_live}</dd>
                <dt>Physicians active</dt>
                <dd>{o.physicians}</dd>
                <dt>Hours saved</dt>
                <dd>{o.ai.totals.hours_saved.toLocaleString()}</dd>
              </dl>
            </Panel>
          </div>
        </>
      )}
    </section>
  );
}
