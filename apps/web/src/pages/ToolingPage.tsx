import { platform } from "../api";
import { ColumnTrend, LineTrend } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Loading, PageHeader, Panel, Stat, pct, usd, usdShort } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range"];
const STATUS: Record<string, string> = { standard: "ok", pilot: "", evaluating: "", retired: "warn" };

export function ToolingPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => platform.tooling(params), [params.range]);
  const d = res.data;
  const std = d?.tools.find((t) => t.id === "claude-code");
  return (
    <section>
      <PageHeader
        title="AI tooling strategy: one standard, a pilot and an exit"
        sub="Which AI engineering tools we run, why, how widely each is used and what each costs against the hours it gives back. Every model is benchmarked on the same golden datasets before it is approved."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load AI tooling: {res.error}</p>}
      {!d && !res.error && <Loading what="AI tooling" />}
      {d && (
        <>
          <div className="hero-stats">
            <Stat
              label="AI tooling spend per month"
              value={<span data-testid="tool-spend">{usd(d.totals.cost_month_now)}</span>}
              sub={`${usd(d.totals.cost_per_engineer_month)} per engineer · from ${usd(d.totals.cost_month_jan)} in January`}
            />
            <Stat
              label="Value per tool dollar"
              value={d.totals.value_per_dollar == null ? "–" : `${d.totals.value_per_dollar}×`}
              sub={`${d.totals.hours_saved.toLocaleString("en-US")} engineer hours saved for ${usdShort(d.totals.cost_range)}`}
              tone="good"
            />
            <Stat
              label="Standard: Claude Code"
              value={pct(std?.share_now, 0)}
              sub={`of engineers active · ${std?.cost_per_hour_saved != null ? `${usd(std.cost_per_hour_saved)} per hour saved` : ""}`}
            />
            <Stat label="Tools in the portfolio" value={d.tools.length} sub={d.tools.map((t) => t.status).filter((s) => s === "standard").length + " standard · others pilot, evaluating or retired"} />
          </div>

          <Panel title="Portfolio" sub="Status decides where a tool may run: standard tools in the delivery pipeline, pilot and evaluating tools on benchmarks only.">
            <table className="compact" aria-label="AI tooling portfolio">
              <thead>
                <tr>
                  <th>Tool</th>
                  <th>Used for</th>
                  <th>Status</th>
                  <th className="num">Active now</th>
                  <th className="num">Cost / month</th>
                  <th className="num">Cost in range</th>
                  <th className="num">Measured runs</th>
                  <th>Why</th>
                </tr>
              </thead>
              <tbody>
                {d.tools.map((t) => (
                  <tr key={t.id}>
                    <td><strong>{t.name}</strong><div className="muted small">{t.vendor}</div></td>
                    <td>{t.category}</td>
                    <td><span className={`pill ${STATUS[t.status] ?? ""}`}>{t.status}</span></td>
                    <td className="num">{t.share_now == null ? "–" : pct(t.share_now, 0)}</td>
                    <td className="num">{t.cost_month_now == null ? "–" : usd(t.cost_month_now)}</td>
                    <td className="num">{usd(t.cost_range)}</td>
                    <td className="num">{t.measured_runs ? `${t.measured_runs} · ${usd(t.measured_cost_usd)}` : "–"}</td>
                    <td className="small">{t.why}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">Active now: share of engineers for coding tools, share of CI runs with an agent step for Bedrock. Measured runs: agent and evaluation runs recorded on this system.</p>
          </Panel>

          <Panel title="Adoption by tool" sub="Claude Code replaced inline completion by June; Bedrock agents joined the pipeline in September; Codex is in a controlled pilot.">
            <div className="grid-4 multiples">
              {d.tools.map((t) => (
                <div key={t.id}>
                  <h4>{t.name}</h4>
                  <LineTrend
                    label={`${t.name} adoption by month`}
                    points={d.months.map((m) => ({ label: m.label, value: (m[`${t.id}_share`] as number | null) ?? null, dim: !m.in_range }))}
                    format={(n) => pct(n, 0)}
                  />
                </div>
              ))}
            </div>
          </Panel>

          <div className="grid-2">
            <Panel title="AI tooling spend by month" sub="All tools. Claude Code is priced per active engineer, the same figure the Business Value screen uses.">
              <ColumnTrend
                label="AI tooling spend by month"
                points={d.months.map((m) => ({ label: m.label, value: m.total_cost, dim: !m.in_range }))}
                format={usdShort}
              />
            </Panel>
            <Panel title="Principles" sub="How we choose and retire tools.">
              <ol className="principles" aria-label="Principles">
                {d.principles.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ol>
            </Panel>
          </div>
        </>
      )}
    </section>
  );
}
