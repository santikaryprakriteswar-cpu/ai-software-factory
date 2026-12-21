import { ops } from "../api";
import { BarList, DataTable, JCurve } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Loading, PageHeader, Panel, Stat, monthName, pct, usd, usdShort } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "team", "lens"];
const short = (key: string | null | undefined) => monthName(key).split(" ")[0];

export function ValuePage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const value = useAsync(() => ops.value(params), [params.range, params.team, params.lens]);
  const v = value.data;
  const t = v?.totals;

  return (
    <section>
      <PageHeader
        title="Business value of AI-assisted engineering"
        sub="12 months of Claude Code across Cirventis engineering: what it cost, what it returned, and when it paid back."
      />
      <FilterBar keys={KEYS} />
      {value.error && <p role="alert">Could not load value data: {value.error}</p>}
      {!v && !value.error && <Loading what="value data" />}
      {v && t && (
        <>
          <div className="hero-stats">
            <Stat
              label="Cumulative net value"
              value={usdShort(v.months[v.months.length - 1]?.cumulative_net ?? 0)}
              tone="good"
              sub={`since ${monthName(v.months[0]?.month)}`}
            />
            <Stat
              label="Payback"
              value={v.payback_months ? `Month ${v.payback_months}` : "Not yet"}
              tone={v.payback_months && v.payback_months <= 3 ? "good" : undefined}
              sub={
                v.payback_month
                  ? `${monthName(v.payback_month)}${v.trough ? `, after a ${usdShort(v.trough.cumulative_net)} trough` : ""}`
                  : ""
              }
            />
            <Stat
              label="Run-rate net value / year"
              value={usdShort(t.run_rate_net_annual_usd)}
              tone="good"
              sub={t.run_rate_roi ? `${t.run_rate_roi}× return on AI spend in ${short(t.run_rate_month)}` : ""}
            />
            <Stat label="Weekly active on Claude Code" value={pct(t.adoption_latest, 0)} sub={`${v.engineers} engineers`} />
          </div>

          <Panel title="Investor view" sub="The same numbers in the terms a board or an operating partner asks for, for the selected range.">
            <dl className="facts facts-row">
              <dt>Return on AI investment</dt>
              <dd data-testid="roi">{t.roi_multiple ? `${t.roi_multiple}×` : "–"}</dd>
              <dt>AI investment (tools + training)</dt>
              <dd>{usd(t.ai_investment_usd)}</dd>
              <dt>Cost per engineer per month</dt>
              <dd>{usd(t.cost_per_engineer_month_usd)}</dd>
              <dt>Net value vs. engineering payroll</dt>
              <dd>{pct(t.net_value_pct_of_engineering_cost, 1)}</dd>
              <dt>Capacity freed</dt>
              <dd>{t.fte_equivalent} FTE</dd>
            </dl>
          </Panel>

          <Panel
            className="hero"
            title="The J-curve: cumulative net value of AI-assisted engineering"
            sub={
              v.lens === "business"
                ? "Engineer time saved plus the attributed share of B2B and HelixVM revenue growth, minus AI spend and training."
                : "Engineer time saved at the loaded hourly rate, minus AI spend and training time. Business growth not included."
            }
          >
            <JCurve months={v.months} milestones={v.milestones} payback={v.payback_month} format={usdShort} />
            <DataTable
              head={["Month", "Active", "Skill runs", "Hours saved", "Time value", "Business", "AI spend", "Training", "Net", "Cumulative"]}
              rows={v.months.map((m) => [
                m.label, m.active_engineers, m.runs, m.hours_saved, usd(m.gross_value), usd(m.business_uplift),
                usd(m.ai_spend), usd(m.training_cost), usd(m.net_value), usd(m.cumulative_net),
              ])}
            />
          </Panel>

          <div className="grid-3">
            <Panel title="Utilization" sub="Is the team using it?">
              <dl className="facts">
                <dt>Skill runs</dt>
                <dd>{t.runs.toLocaleString()}</dd>
                <dt>Weekly active engineers</dt>
                <dd>{pct(t.adoption_latest, 0)}</dd>
                <dt>Most-used workflow</dt>
                <dd>{v.categories[0]?.name ?? "–"}</dd>
              </dl>
            </Panel>
            <Panel title="Impact" sub="What did it change?">
              <dl className="facts">
                <dt>Engineer hours saved</dt>
                <dd>{t.hours_saved.toLocaleString()}</dd>
                <dt>Per engineer per week</dt>
                <dd>{t.hours_per_engineer_week} h</dd>
                <dt>Capacity added</dt>
                <dd>{t.fte_equivalent} FTE</dd>
              </dl>
            </Panel>
            <Panel title="Cost & return" sub="Was it worth it?">
              <dl className="facts">
                <dt>AI spend</dt>
                <dd>{usd(t.ai_spend_usd)}</dd>
                <dt>Training time</dt>
                <dd>{usd(t.training_cost_usd)}</dd>
                <dt>Net value in range</dt>
                <dd className="good-text" data-testid="net-value">{usd(t.net_value_usd)}</dd>
                <dt>Return on total cost</dt>
                <dd>{t.roi_multiple ? `${t.roi_multiple}×` : "–"}</dd>
              </dl>
            </Panel>
          </div>

          <div className="grid-2">
            <Panel title="Value by workflow" sub="Engineer hours saved, by Claude Code skill category">
              <BarList
                rows={v.categories.map((c) => ({ name: c.name, value: c.value_usd, note: `${c.hours_saved.toLocaleString()} h · ${c.runs} runs` }))}
                format={usdShort}
              />
            </Panel>
            <Panel title="Value by team" sub="Where the time went back into the roadmap">
              <BarList
                rows={v.teams.map((c) => ({ name: c.name, value: c.value_usd, note: `${c.hours_saved.toLocaleString()} h · ${c.runs} runs` }))}
                format={usdShort}
                color={3}
              />
            </Panel>
          </div>
          <p className="footnote">
            Measured with the DX AI Measurement Framework (utilization → impact → cost). Hours saved per run =
            timed manual baseline − assisted time for that workflow, scaled by the impact realized that month.
            Loaded rate {usd(v.hourly_rate_usd)}/h. Reported per team, never per individual.
          </p>
        </>
      )}
    </section>
  );
}
