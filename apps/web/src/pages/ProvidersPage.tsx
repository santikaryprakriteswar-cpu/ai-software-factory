import { api, insights } from "../api";
import { ColumnTrend, LineTrend } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { KpiTile, Loading, PageHeader, Panel, num } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "region"];
const fmt = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });

export function ProvidersPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => insights.providers(params), [params.range, params.region]);
  const providers = useAsync(() => api.listProviders());
  const appts = useAsync(() => api.listAppointments());
  const d = res.data;
  const nameOf = (id: number) => providers.data?.find((p) => p.id === id);

  return (
    <section>
      <PageHeader
        title="Provider network (Cirventis Doctor)"
        sub="The clinical workspace: verified insurance, completed triage and a pre-drafted SOAP note before the physician opens the chart."
      >
        {d && (
          <div className="head-facts">
            <span><b>{d.physicians}</b> physicians active</span>
            {d.states_covered && <span><b>{d.states_covered}</b> states</span>}
            <span><b>24/7</b> coverage</span>
          </div>
        )}
      </PageHeader>
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load provider metrics: {res.error}</p>}
      {!d && !res.error && <Loading what="provider metrics" />}
      {d && (
        <>
          <div className="kpi-grid">
            {d.kpis.map((k) => (
              <KpiTile key={k.id} k={k} />
            ))}
          </div>
          <div className="grid-2">
            <Panel title="Encounters" sub="B2B medical orders + HelixVM visits handled by the network">
              <ColumnTrend label="Encounters by period" points={d.trend.map((t) => ({ label: t.label, value: Number(t.encounters) }))} format={(n) => num(n)} />
            </Panel>
            <div className="grid-2 tight">
              <Panel title="Physician throughput" sub="Encounters per physician-hour">
                <LineTrend label="Encounters per physician-hour" points={d.trend.map((t) => ({ label: t.label, value: Number(t.throughput) }))}
                  baseline={d.kpis[1].baseline} format={(n) => n.toFixed(1)} />
              </Panel>
              <Panel title="Chart prep" sub="Minutes per encounter">
                <LineTrend label="Chart prep minutes" points={d.trend.map((t) => ({ label: t.label, value: Number(t.chart_prep) }))}
                  baseline={d.kpis[2].baseline} format={(n) => n.toFixed(0)} invert />
              </Panel>
            </div>
          </div>
          <Panel title="Upcoming virtual visits" sub="Live schedule from the scheduling service">
            <table className="compact">
              <thead>
                <tr>
                  <th>Physician</th>
                  <th>Specialty</th>
                  <th>Start</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {(appts.data ?? []).slice(0, 8).map((a) => (
                  <tr key={a.id}>
                    <td>{nameOf(a.provider_id)?.name ?? `#${a.provider_id}`}</td>
                    <td>{nameOf(a.provider_id)?.specialty ?? ""}</td>
                    <td>{fmt(a.start_time)}</td>
                    <td><span className={`pill ${a.status}`}>{a.status}</span></td>
                  </tr>
                ))}
                {appts.data?.length === 0 && (
                  <tr>
                    <td colSpan={4} className="muted">No visits scheduled.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </Panel>
        </>
      )}
    </section>
  );
}
