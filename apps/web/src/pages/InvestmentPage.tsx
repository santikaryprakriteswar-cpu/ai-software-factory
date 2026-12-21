import { Fragment, useEffect, useState } from "react";
import { insights, type InvestmentCard, type InvestmentType, type ProgramIncrement } from "../api";
import { PairTrend, ShareColumns } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Delta, Loading, PageHeader, Panel, Stat, pct, usd, usdShort } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "team"];
const hrs = (h: number) => (h >= 48 ? `${(h / 24).toFixed(1)} d` : `${h.toFixed(0)} h`);
const NAMES: [string, string] = ["New products & features", "Sustaining existing products"];

type Row = { key: keyof InvestmentCard; label: string; fmt: (n: number) => string; group: string };
const ROWS: Row[] = [
  { group: "Capacity & cost", key: "capacity_share", label: "Share of engineering capacity", fmt: (n) => pct(n, 0) },
  { group: "Capacity & cost", key: "cost_per_month_usd", label: "Engineering cost per month", fmt: usdShort },
  { group: "Capacity & cost", key: "cost_per_item_usd", label: "Cost per item", fmt: usd },
  { group: "Capacity & cost", key: "hours_per_item", label: "Hands-on hours per item", fmt: (n) => `${n.toFixed(1)} h` },
  { group: "Velocity", key: "items_per_week", label: "Items delivered per week", fmt: (n) => n.toFixed(1) },
  { group: "Velocity", key: "cycle_days", label: "Cycle time (created → done)", fmt: (n) => `${n.toFixed(1)} d` },
  { group: "DORA keys", key: "deployment_frequency_per_week", label: "Deploys per week", fmt: (n) => n.toFixed(1) },
  { group: "DORA keys", key: "lead_time_hours", label: "Change lead time", fmt: hrs },
  { group: "DORA keys", key: "change_fail_rate", label: "Change fail rate", fmt: (n) => pct(n, 1) },
  { group: "DORA keys", key: "recovery_time_hours", label: "Recovery time", fmt: hrs },
  { group: "AI", key: "ai_assisted_share", label: "AI-assisted items", fmt: (n) => pct(n, 0) },
];

// Lead time arrives in hours; the small multiple reads better in days.
const scale = (key: string, v: unknown) =>
  typeof v === "number" ? (key === "lead_time_hours" ? v / 24 : v) : null;

function fmtVal(v: unknown, f: (n: number) => string) {
  return typeof v === "number" ? f(v) : "–";
}

export function InvestmentPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => insights.investment(params), [params.range, params.team]);
  const d = res.data;
  const basePi = d?.pis[0]?.id ?? "the first PI";
  const [piId, setPiId] = useState<string | null>(null);
  useEffect(() => {
    if (d && !d.pis.some((p) => p.id === piId)) setPiId(d.pis.filter((p) => p.status === "done").at(-1)?.id ?? d.pis.at(-1)?.id ?? null);
  }, [d, piId]);

  const lastDone = d?.pis.filter((p) => p.status === "done").at(-1);
  const firstPi = d?.pis[0];
  const target = d?.target_sustaining_capacity ?? null;
  const cmp = (ty: InvestmentType, key: string) => d?.compare[ty].find((r) => r.kpi === key);
  const selectedPi = d?.pis.find((p) => p.id === piId) ?? null;

  return (
    <section>
      <PageHeader
        title="Investment mix: sustaining vs new"
        sub="Where engineering capacity goes between keeping existing products healthy and building new ones. Both get the same scorecard: DORA keys, velocity, quality and cost, with the AI effect on each, by month and by Program Increment."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load the investment mix: {res.error}</p>}
      {!d && !res.error && <Loading what="investment mix" />}
      {d && (
        <>
          <div className="hero-stats">
            <Stat
              label="Capacity on sustaining"
              value={<span data-testid="sustaining-share">{pct(d.current.sustaining.capacity_share, 0)}</span>}
              sub={
                <>
                  from {pct(d.baseline.sustaining.capacity_share, 0)} in {basePi}
                  {target != null && <> · target ≤ {pct(target, 0)}</>}
                </>
              }
            />
            <Stat
              label="Capacity on new products"
              value={pct(d.current.new.capacity_share, 0)}
              sub={<>from {pct(d.baseline.new.capacity_share, 0)} in {basePi}</>}
            />
            <Stat
              label="Sustaining hours AI gave back"
              value={<span data-testid="freed-hours">{d.freed.hours.toLocaleString("en-US")} h</span>}
              sub={`${usd(d.freed.usd)} · ${d.freed.engineer_weeks_per_month} engineer-weeks a month`}
            />
            <Stat
              label="PI predictability"
              value={lastDone?.predictability != null ? pct(lastDone.predictability, 0) : "–"}
              sub={
                lastDone
                  ? `${lastDone.id}, from ${pct(firstPi?.predictability, 0)} in ${firstPi?.id} · SAFe band 80–100%`
                  : "first PI in progress"
              }
            />
          </div>

          <Panel
            title="Where engineering capacity goes"
            sub="Share of hands-on engineering hours by month. Sustaining = defects, upgrades, security and operational work on products already in market."
          >
            <ShareColumns
              label="Capacity share by month: new products vs sustaining"
              names={NAMES}
              target={target != null ? target : null}
              targetLabel={target != null ? `Sustaining target ≤ ${pct(target, 0)}` : undefined}
              points={d.months.map((m) => ({
                label: m.label,
                a: (m.new_capacity_share as number | null) ?? null,
                dim: !m.in_range,
              }))}
            />
          </Panel>

          <Panel
            title="Same scorecard for both"
            sub={`Baseline = first Program Increment (${basePi}, 12 weeks) → selected range${d.team ? ` · ${d.team}` : ""}. Arrows show the change; green is better.`}
          >
            <table className="compact scorecard" aria-label="Investment scorecard">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th className="num"><span className="inv-head"><span className="sw s1" />New: {basePi}</span></th>
                  <th className="num">Now</th>
                  <th className="num">Change</th>
                  <th className="num"><span className="inv-head"><span className="sw s2" />Sustaining: {basePi}</span></th>
                  <th className="num">Now</th>
                  <th className="num">Change</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map((r, i) => {
                  const cn = cmp("new", r.key as string);
                  const cs = cmp("sustaining", r.key as string);
                  return (
                    <Fragment key={r.key}>
                      {(i === 0 || ROWS[i - 1].group !== r.group) && (
                        <tr className="group">
                          <td colSpan={7}>{r.group}</td>
                        </tr>
                      )}
                      <tr>
                        <td>{r.label}</td>
                        <td className="num">{fmtVal(d.baseline.new[r.key], r.fmt)}</td>
                        <td className="num"><strong>{fmtVal(d.current.new[r.key], r.fmt)}</strong></td>
                        <td className="num">{cn ? <Delta change={cn.change} improved={cn.improved} /> : "–"}</td>
                        <td className="num">{fmtVal(d.baseline.sustaining[r.key], r.fmt)}</td>
                        <td className="num"><strong>{fmtVal(d.current.sustaining[r.key], r.fmt)}</strong></td>
                        <td className="num">{cs ? <Delta change={cs.change} improved={cs.improved} /> : "–"}</td>
                      </tr>
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </Panel>

          <Panel title="Quality and speed, month by month" sub="Legacy code is riskier to change until tests exist; AI-written regression tests close that gap.">
            <div className="legend">
              <span><span className="sw s1" />{NAMES[0]}</span>
              <span><span className="sw s2" />{NAMES[1]}</span>
            </div>
            <div className="grid-4">
              {(
                [
                  ["change_fail_rate", "Change fail rate", (n: number) => pct(n, 0)],
                  ["lead_time_hours", "Change lead time (days)", (n: number) => `${n.toFixed(0)} d`],
                  ["cycle_days", "Cycle time", (n: number) => `${n.toFixed(1)} d`],
                  ["hours_per_item", "Hands-on hours per item", (n: number) => `${n.toFixed(0)} h`],
                ] as [string, string, (n: number) => string][]
              ).map(([key, title, f]) => (
                <div key={key}>
                  <h4 className="small-title">{title}</h4>
                  <PairTrend
                    label={`${title}: new vs sustaining by month`}
                    labels={d.months.map((m) => m.label)}
                    a={d.months.map((m) => scale(key, m[`new_${key}`]))}
                    b={d.months.map((m) => scale(key, m[`sustaining_${key}`]))}
                    names={NAMES}
                    format={f}
                  />
                </div>
              ))}
            </div>
          </Panel>

          <Panel
            title="Program Increments (SAFe)"
            sub="12-week PIs: five two-week development iterations plus an Innovation & Planning iteration. Predictability (SAFe) = business value achieved by all objectives, committed and stretch, ÷ planned business value of committed objectives; 80–100% is healthy."
          >
            <table className="compact" aria-label="Program Increments">
              <thead>
                <tr>
                  <th>PI</th>
                  <th className="num">Predictability</th>
                  <th className="num">Objectives</th>
                  <th className="num">Business value</th>
                  <th className="num">Dependencies on time</th>
                  <th className="num">Sustaining capacity</th>
                  <th className="num">Deploys</th>
                  <th className="num">Fail rate new / sustaining</th>
                </tr>
              </thead>
              <tbody>
                {d.pis.map((p) => (
                  <tr key={p.id} className={`clickable ${p.id === piId ? "selected" : ""}`} onClick={() => setPiId(p.id)}>
                    <td>
                      <button type="button" className="link" aria-pressed={p.id === piId}>{p.id}</button>
                      <div className="small muted">{p.status === "current" ? "in progress" : `${p.from.slice(5)} → ${p.to.slice(5)}`}</div>
                    </td>
                    <td className={`num ${predClass(p, d.pi_target)}`}>
                      {p.status === "current" ? "–" : pct(p.predictability, 0)}
                      {p.status === "current" && <div className="small muted">in progress</div>}
                    </td>
                    <td className="num">{p.accepted}/{p.committed} accepted · {p.stretch_accepted}/{p.stretch} stretch</td>
                    <td className="num">
                      {p.actual_bv} / {p.planned_bv}
                      {p.actual_bv_stretch > 0 && <div className="small muted">incl. {p.actual_bv_stretch} from stretch</div>}
                    </td>
                    <td className="num">
                      {p.dependencies_on_time}/{p.dependencies}
                      {p.dependencies_missed > 0 && <span className="small bad-text"> · {p.dependencies_missed} missed</span>}
                    </td>
                    <td className="num">{pct(p.sustaining_capacity_share, 0)}</td>
                    <td className="num">{p.deploys}</td>
                    <td className="num">{pct(p.new_change_fail_rate, 0)} / {pct(p.sustaining_change_fail_rate, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {selectedPi && <PiObjectives pi={selectedPi} />}
          </Panel>
        </>
      )}
    </section>
  );
}

function predClass(p: ProgramIncrement, band: [number, number]) {
  if (p.predictability == null || p.status === "current") return "";
  return p.predictability >= band[0] ? "good-text" : "bad-text";
}

const DEP: Record<string, string> = { on_time: "on time", late: "late", missed: "missed" };

function PiObjectives({ pi }: { pi: ProgramIncrement }) {
  return (
    <>
      <h4 className="small-title">
        {pi.id} objectives: {pi.objectives} across teams, {pi.sustaining_objectives} sustaining
      </h4>
      <table className="compact" aria-label={`${pi.id} objectives`}>
        <thead>
          <tr>
            <th>Team</th>
            <th>Objective</th>
            <th>Type</th>
            <th className="num">Business value (plan → actual)</th>
            <th>Depends on</th>
          </tr>
        </thead>
        <tbody>
          {pi.objective_list.map((o, i) => (
            <tr key={`${o.team}-${o.title}-${i}`}>
              <td>{o.team}</td>
              <td>
                {o.title}
                {!o.committed && <span className="small muted"> (stretch)</span>}
              </td>
              <td><span className={`pill ${o.investment}`}>{o.investment === "new" ? "New" : "Sustaining"}</span></td>
              <td className="num">
                {o.planned_bv} → {o.actual_bv ?? <span className="muted">open</span>}
              </td>
              <td>
                {o.depends_on ? (
                  <>
                    {o.depends_on} <span className={`pill ${o.dependency_status}`}>{DEP[o.dependency_status] ?? ""}</span>
                  </>
                ) : (
                  <span className="muted">–</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
