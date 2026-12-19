import { insights, type FlowChange, type FlowSummary, type StageId } from "../api";
import { LineTrend, PairTrend } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Delta, Loading, PageHeader, Panel, Stat, monthName, pct } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "team"];
const STAGE_CLASS: Record<StageId, string> = { coding: "s1", pickup: "s2", review: "s3", deploy: "s4" };

export const hrs = (h: number | null | undefined) =>
  h == null ? "–" : h >= 48 ? `${(h / 24).toFixed(1)} d` : `${h.toFixed(h < 10 ? 1 : 0)} h`;
const shortMonth = (k: string) => new Date(`${k}-15T00:00:00`).toLocaleString("en-US", { month: "short" });
const lines = (n: number | null | undefined) => (n == null ? "–" : `${Math.round(n)} lines`);

function fmtChange(c: FlowChange, v: number | null) {
  if (v == null) return "–";
  if (c.unit === "pct") return pct(v, 1);
  if (c.unit === "hours") return hrs(v);
  if (c.unit === "lines") return lines(v);
  return v.toFixed(1);
}

function relChange(c: FlowChange) {
  if (c.before == null || c.after == null || c.before === 0) return null;
  return (c.after - c.before) / c.before;
}

/** One horizontal 100% bar: where a typical PR's time goes, stage by stage. */
function StageBar({ label, s }: { label: string; s: FlowSummary }) {
  return (
    <div className="stage-row">
      <div className="stage-label">
        <strong>{label}</strong>
        <span className="muted">{hrs(s.cycle_hours)} first commit → production</span>
      </div>
      <div className="stage-bar" role="img" aria-label={`${label}: ${s.split.map((x) => `${x.name} ${pct(x.share, 0)}`).join(", ")}`}>
        {s.split.map((x) =>
          x.share > 0 ? (
            <span key={x.stage} className={`seg ${STAGE_CLASS[x.stage]}`} style={{ flexGrow: x.share }} title={`${x.name}: ${hrs(x.hours)} (${pct(x.share, 0)})`}>
              {x.share >= 0.12 ? hrs(x.hours) : ""}
            </span>
          ) : null,
        )}
      </div>
    </div>
  );
}

export function CodeFlowPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => insights.codeFlow(params), [params.range, params.team]);
  const d = res.data;
  const labels = d?.months.map((m) => m.label) ?? [];
  const pts = (k: keyof NonNullable<typeof d>["months"][number]) =>
    d?.months.map((m) => ({ label: m.label, value: (m[k] as number | null) ?? null, dim: !m.in_range })) ?? [];
  const cur = d?.current;
  const base = d?.baseline;

  return (
    <section>
      <PageHeader
        title="Code flow: faster, without breaking more?"
        sub="Every merged pull request from first commit to production: where the time goes, how big changes are, and whether AI-assisted code made delivery less stable."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load code flow: {res.error}</p>}
      {!d && !res.error && <Loading what="code flow" />}
      {d && cur && base && (
        <>
          <Panel
            title="Faster, but breaking more?"
            sub="DORA has found that AI adoption tends to raise throughput and instability together. This sets AI adoption against change fail rate, rework and PR size, January baseline vs the selected range."
          >
            <div className={`verdict ${d.verdict.faster && !d.verdict.breaking_more ? "good" : d.verdict.breaking_more ? "bad" : ""}`}>
              <strong data-testid="verdict">{d.verdict.headline}</strong>
              {d.peak && (
                <span>
                  Instability peaked in {monthName(d.peak.month)} at {pct(d.peak.change_fail_rate, 0)} change fail rate, as AI-written code
                  outpaced review. The guardrails below brought it back under the baseline.
                </span>
              )}
            </div>
            <table className="compact" aria-label="Speed and stability">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th />
                  <th className="num">January</th>
                  <th className="num">Selected range</th>
                  <th className="num">Change</th>
                </tr>
              </thead>
              <tbody>
                {d.verdict.changes.map((c) => (
                  <tr key={c.label}>
                    <td>{c.label}</td>
                    <td><span className={`pill ${c.area === "speed" ? "new" : "sustaining"}`}>{c.area === "speed" ? "speed" : "stability"}</span></td>
                    <td className="num">{fmtChange(c, c.before)}</td>
                    <td className="num"><strong>{fmtChange(c, c.after)}</strong></td>
                    <td className="num"><Delta change={relChange(c)} improved={c.better} /></td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="grid-4 multiples">
              <div>
                <h4>AI-assisted PRs</h4>
                <LineTrend label="Share of PRs that are AI-assisted by month" points={pts("ai_share")} format={(n) => pct(n, 0)} />
              </div>
              <div>
                <h4>Change fail rate</h4>
                <LineTrend label="Change fail rate by month" points={pts("change_fail_rate")} baseline={d.months[0]?.change_fail_rate} format={(n) => pct(n, 0)} invert />
              </div>
              <div>
                <h4>Rework within {d.rework_days} days</h4>
                <LineTrend label="PR rework rate by month" points={pts("rework_rate")} baseline={d.months[0]?.rework_rate} format={(n) => pct(n, 0)} invert />
              </div>
              <div>
                <h4>Median PR size</h4>
                <PairTrend
                  label="Median PR size by month: AI-assisted vs without AI"
                  labels={labels}
                  a={d.months.map((m) => m.ai_median_lines)}
                  b={d.months.map((m) => m.human_median_lines)}
                  names={["AI-assisted", "Without AI"]}
                  format={(n) => `${Math.round(n)}`}
                />
                <div className="legend small-legend">
                  <span><span className="sw s1" />AI-assisted</span>
                  <span><span className="sw s2" />Without AI</span>
                </div>
              </div>
            </div>

            <h4>Guardrails that turned it around</h4>
            <ol className="guardrails" aria-label="Guardrails">
              {d.guardrails.map((g) => (
                <li key={g.title}>
                  <span className="pill">{shortMonth(g.month)}</span> {g.title}
                </li>
              ))}
            </ol>

            <table className="compact" aria-label="AI-assisted vs without AI">
              <thead>
                <tr>
                  <th>Selected range</th>
                  <th className="num">PRs</th>
                  <th className="num">Median size</th>
                  <th className="num">Over {d.budget_lines} lines</th>
                  <th className="num">Caused a failure</th>
                  <th className="num">Reworked</th>
                  <th className="num">Time to first review</th>
                  <th className="num">Cycle time</th>
                </tr>
              </thead>
              <tbody>
                {([["AI-assisted", cur.ai], ["Without AI", cur.human]] as const).map(([name, s]) => (
                  <tr key={name}>
                    <td>{name}</td>
                    <td className="num">{s.prs.toLocaleString("en-US")}</td>
                    <td className="num">{lines(s.median_lines)}</td>
                    <td className="num">{pct(s.over_budget_share, 0)}</td>
                    <td className="num">{pct(s.fail_rate, 1)}</td>
                    <td className="num">{pct(s.rework_rate, 1)}</td>
                    <td className="num">{hrs(s.pickup_hours)}</td>
                    <td className="num">{hrs(s.cycle_hours)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <div className="hero-stats">
            <Stat
              label="PR cycle time"
              value={<span data-testid="cycle">{hrs(cur.flow.cycle_hours)}</span>}
              sub={`first commit → production · from ${hrs(base.flow.cycle_hours)} in January`}
            />
            <Stat
              label="Time to first review"
              value={<span data-testid="pickup">{hrs(cur.flow.pickup_hours)}</span>}
              sub={`75% within ${hrs(cur.flow.pickup_p75_hours)} · from ${hrs(base.flow.pickup_hours)} in January`}
            />
            <Stat
              label="Median PR size"
              value={lines(cur.flow.median_lines)}
              sub={`${pct(cur.flow.over_budget_share, 0)} over the ${d.budget_lines}-line budget · from ${lines(base.flow.median_lines)}`}
            />
            <Stat
              label="PRs per engineer per week"
              value={cur.flow.per_engineer_week.toFixed(1)}
              sub={`${cur.flow.prs.toLocaleString("en-US")} PRs to production · from ${base.flow.per_engineer_week.toFixed(1)}`}
            />
          </div>

          <Panel
            title="Where a PR's time goes"
            sub="Cycle time split into coding, waiting for the first review, review and merge to production. Waiting is the stage AI does not fix by itself: the review pickup SLO did."
          >
            <div className="legend">
              {d.stages.map((s) => (
                <span key={s.id} title={s.detail}>
                  <span className={`sw ${STAGE_CLASS[s.id]}`} />
                  {s.name}
                </span>
              ))}
            </div>
            <StageBar label="January" s={base.flow} />
            <StageBar label="Selected range" s={cur.flow} />
            <table className="compact" aria-label="Cycle time by stage">
              <thead>
                <tr>
                  <th>Stage</th>
                  <th>Measured from</th>
                  <th className="num">January</th>
                  <th className="num">Selected range</th>
                  <th className="num">Share now</th>
                </tr>
              </thead>
              <tbody>
                {cur.flow.split.map((x, i) => (
                  <tr key={x.stage}>
                    <td><span className={`sw ${STAGE_CLASS[x.stage]}`} /> {x.name}</td>
                    <td className="muted">{x.detail.replace("->", "→")}</td>
                    <td className="num">{hrs(base.flow.split[i]?.hours)}</td>
                    <td className="num"><strong>{hrs(x.hours)}</strong></td>
                    <td className="num">{pct(x.share, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="grid-4 multiples">
              <div>
                <h4>Time to first review (median)</h4>
                <LineTrend label="Time to first review by month" points={pts("pickup_hours")} baseline={d.months[0]?.pickup_hours} format={(n) => hrs(n)} invert />
              </div>
              <div>
                <h4>PR cycle time (median)</h4>
                <LineTrend label="PR cycle time by month" points={pts("cycle_hours")} baseline={d.months[0]?.cycle_hours} format={(n) => hrs(n)} invert />
              </div>
            </div>
          </Panel>

          <Panel title="PR size vs quality" sub={`Selected range. Bigger changes fail and get reworked more often, which is why the ${d.budget_lines}-line budget exists.`}>
            <table className="compact" aria-label="PR size vs quality">
              <thead>
                <tr>
                  <th>Size</th>
                  <th>Lines changed</th>
                  <th className="num">PRs</th>
                  <th className="num">Share</th>
                  <th className="num">Caused a failure</th>
                  <th className="num">Reworked</th>
                  <th className="num">Time to first review</th>
                </tr>
              </thead>
              <tbody>
                {d.buckets.map((b) => (
                  <tr key={b.bucket}>
                    <td><strong>{b.bucket}</strong></td>
                    <td className="muted">{b.range}</td>
                    <td className="num">{b.prs}</td>
                    <td className="num">{pct(b.share, 0)}</td>
                    <td className="num">{b.prs ? pct(b.fail_rate, 1) : "–"}</td>
                    <td className="num">{b.prs ? pct(b.rework_rate, 1) : "–"}</td>
                    <td className="num">{hrs(b.pickup_hours)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel title="Latest pull requests in production" sub={d.team ? d.team : "All teams"}>
            <table className="compact" aria-label="Latest pull requests">
              <thead>
                <tr>
                  <th>PR</th>
                  <th>Team</th>
                  <th>Jira</th>
                  <th />
                  <th className="num">Lines</th>
                  <th className="num">Coding</th>
                  <th className="num">Waiting</th>
                  <th className="num">Review</th>
                  <th className="num">To prod</th>
                  <th>Outcome</th>
                </tr>
              </thead>
              <tbody>
                {d.recent.map((p) => (
                  <tr key={`${p.team}-${p.number}`}>
                    <td>#{p.number}</td>
                    <td>{p.team}</td>
                    <td>{p.jira_key}</td>
                    <td>{p.ai_assisted ? <span className="pill new">AI-assisted</span> : null}</td>
                    <td className={`num ${p.lines > d.budget_lines ? "bad-text" : ""}`}>{p.lines}</td>
                    <td className="num">{hrs(p.coding_hours)}</td>
                    <td className="num">{hrs(p.pickup_hours)}</td>
                    <td className="num">{hrs(p.review_hours)}</td>
                    <td className="num">{hrs(p.deploy_hours)}</td>
                    <td>
                      {p.caused_failure ? (
                        <span className="pill warn">caused a failure</span>
                      ) : p.reworked ? (
                        <span className="pill warn">reworked</span>
                      ) : (
                        <span className="pill ok">clean</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </>
      )}
    </section>
  );
}
