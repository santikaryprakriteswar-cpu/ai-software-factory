import { insights } from "../api";
import { BarList, ColumnTrend, DataTable, Funnel } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { KpiTile, Loading, PageHeader, Panel, num, usdShort } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "region", "visit_type", "payer", "condition", "channel"];

export function B2CPage() {
  const { filters, meta } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => insights.b2c(params), [
    params.range, params.region, params.visit_type, params.payer, params.condition, params.channel,
  ]);
  const d = res.data;
  const brand = meta?.organization.b2c_brand ?? "HelixVM";

  return (
    <section>
      <PageHeader
        title={`${brand} (B2C)`}
        sub="24/7 nationwide virtual care: FastTrack and video visits, prescriptions, refills and lab orders. Treatment first, payment last."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load {brand} metrics: {res.error}</p>}
      {!d && !res.error && <Loading what={`${brand} metrics`} />}
      {d && (
        <>
          <div className="kpi-grid">
            {d.kpis.map((k) => (
              <KpiTile key={k.id} k={k} />
            ))}
          </div>
          <div className="grid-2">
            <Panel title="Completed visits" sub="Check-ins that ended with an Rx or care plan">
              <ColumnTrend
                label="Completed visits by period"
                points={d.trend.map((t) => ({ label: t.label, value: Number(t.visits) }))}
                format={(n) => num(n)}
                color={2}
              />
              <DataTable
                head={["Period", "Check-ins", "Visits", "Minutes to treatment", "CSAT", "Revenue"]}
                rows={d.trend.map((t) => [t.label, num(Number(t.checkins)), num(Number(t.visits)), Number(t.ttt_min).toFixed(0),
                  Number(t.csat).toFixed(2), usdShort(Number(t.revenue))])}
              />
            </Panel>
            <Panel title="Patient journey" sub="Check-in → medical questions → payment → physician → Rx">
              <Funnel stages={d.funnel} currentLabel={filters.range === "12m" ? "Last 12 months" : "Selected range"} />
            </Panel>
          </div>
          <div className="grid-2">
            <Panel title="What patients come for" sub="Completed visits per month by condition">
              <BarList rows={d.conditions.map((c) => ({ name: c.name, value: c.visits_per_month, note: `${c.ttt_min.toFixed(0)} min to treatment` }))} format={(n) => num(n)} color={2} />
            </Panel>
            <div className="stack">
              <Panel title="Acquisition channel">
                <BarList rows={d.channels.map((c) => ({ name: c.name, value: c.visits_per_month }))} format={(n) => num(n)} />
              </Panel>
              <div className="grid-2 tight">
                <Panel title="Visit type">
                  <BarList rows={d.visit_types.map((c) => ({ name: c.name, value: c.visits_per_month, note: `${c.ttt_min.toFixed(0)} min` }))} format={(n) => num(n)} color={3} />
                </Panel>
                <Panel title="Payment">
                  <BarList rows={d.payers.map((c) => ({ name: c.name, value: c.visits_per_month }))} format={(n) => num(n)} color={3} />
                </Panel>
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
