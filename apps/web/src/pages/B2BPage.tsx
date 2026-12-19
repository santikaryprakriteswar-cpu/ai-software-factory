import { insights } from "../api";
import { BarList, ColumnTrend, DataTable, Funnel } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { KpiTile, Loading, PageHeader, Panel, num, pct, usdShort } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "segment", "region"];

export function B2BPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => insights.b2b(params), [params.range, params.segment, params.region]);
  const d = res.data;
  const rangeName = filters.range === "12m" ? "Last 12 months" : "Selected range";

  return (
    <section>
      <PageHeader
        title="Cirventis Marketplace (B2B)"
        sub="DME suppliers, pharmacies, digital health brands and other fulfillment partners receive documented, claim-ready medical orders from the 50-state provider network."
      >
        {d && (
          <div className="head-facts">
            <span><b>{d.partners_live}</b> partners live</span>
            <span><b>{d.new_partners.toFixed(0)}</b> onboarded in range</span>
          </div>
        )}
      </PageHeader>
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load B2B metrics: {res.error}</p>}
      {!d && !res.error && <Loading what="B2B metrics" />}
      {d && (
        <>
          <div className="kpi-grid">
            {d.kpis.map((k) => (
              <KpiTile key={k.id} k={k} />
            ))}
          </div>
          <div className="grid-2">
            <Panel title="Claim-ready orders" sub="Signed medical orders delivered to partners">
              <ColumnTrend
                label="Claim-ready orders by period"
                points={d.trend.map((t) => ({ label: t.label, value: Number(t.orders) }))}
                format={(n) => num(n)}
              />
              <DataTable
                head={["Period", "Referrals", "Orders", "First-pass", "Turnaround (h)", "Revenue"]}
                rows={d.trend.map((t) => [t.label, num(Number(t.referrals)), num(Number(t.orders)), pct(Number(t.first_pass)),
                  Number(t.turnaround_h).toFixed(1), usdShort(Number(t.revenue))])}
              />
            </Panel>
            <Panel title="Referral-to-order funnel" sub="Share of referrals reaching each stage">
              <Funnel stages={d.funnel} currentLabel={rangeName} />
            </Panel>
          </div>
          <div className="grid-2">
            <Panel title="Partner segments" sub="Orders, approval and speed by segment">
              <table className="compact">
                <thead>
                  <tr>
                    <th>Segment</th>
                    <th>Partners</th>
                    <th>Orders / mo</th>
                    <th>First-pass</th>
                    <th>Turnaround</th>
                    <th>Go-live</th>
                  </tr>
                </thead>
                <tbody>
                  {d.segments.map((s) => (
                    <tr key={s.id} className={filters.segment === s.id ? "selected" : ""}>
                      <td>{s.name}</td>
                      <td>{s.partners}</td>
                      <td>{num(s.orders_per_month)}</td>
                      <td>{pct(s.first_pass)}</td>
                      <td>{s.turnaround_h} h</td>
                      <td>{s.onboarding_days} d</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <Panel title="Orders by region" sub="Monthly claim-ready orders">
              <BarList rows={d.regions.map((r) => ({ name: r.name, value: r.orders_per_month }))} format={(n) => num(n)} color={3} />
            </Panel>
          </div>
        </>
      )}
    </section>
  );
}
