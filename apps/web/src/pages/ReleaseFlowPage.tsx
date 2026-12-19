import { useEffect, useState } from "react";
import { release, type EvidencePack, type Readiness, type TrainRelease } from "../api";
import { ColumnTrend } from "../components/charts";
import { FilterBar, pick, useFilters, type FilterKey } from "../components/filters";
import { Loading, PageHeader, Panel, Stat, pct } from "../components/ui";
import { useAsync } from "../components/useAsync";

const KEYS: FilterKey[] = ["range", "team"];
const days = (n: number | null | undefined) => (n == null ? "–" : `${n.toFixed(1)} d`);
const hrs = (h: number | null) => (h == null ? "–" : h >= 48 ? `${(h / 24).toFixed(1)} d` : `${h.toFixed(1)} h`);
const STATUS: Record<TrainRelease["status"], string> = { released: "Released", validating: "Release candidate in the gates", building: "In development" };

export function ReleaseFlowPage() {
  const { filters } = useFilters();
  const params = pick(filters, KEYS);
  const res = useAsync(() => release.flow(params), [params.range, params.team]);
  const d = res.data;
  const [version, setVersion] = useState<string | null>(null);
  useEffect(() => {
    if (d && !d.releases.some((r) => r.version === version))
      setVersion(d.releases.filter((r) => r.status === "released").at(-1)?.version ?? d.releases.at(-1)?.version ?? null);
  }, [d, version]);
  const rel = d?.releases.find((r) => r.version === version) ?? null;
  const released = d?.releases.filter((r) => r.status === "released") ?? [];
  const first = released[0];
  const last = released.at(-1);

  return (
    <section>
      <PageHeader
        title="Release flow: Kanban and the PI release train"
        sub="Two operating modes on one delivery platform. Sustaining flows continuously behind feature flags; cross-product releases ride the PI release train: develop on cadence, release on demand. One build is promoted through every gate, and each gate's result becomes validation evidence."
      />
      <FilterBar keys={KEYS} />
      {res.error && <p role="alert">Could not load release flow: {res.error}</p>}
      {!d && !res.error && <Loading what="release flow" />}
      {d && (
        <>
          <div className="grid-2">
            <Panel title="Sustaining: Kanban flow" sub={`Continuous delivery of defects, upgrades and operational work${d.team ? ` · ${d.team}` : ""}. Managed by flow, not by plan.`}>
              <div className="hero-stats compact-stats">
                <Stat label="Throughput" value={`${d.kanban.throughput_per_week}/wk`} sub={`from ${d.kanban_baseline.throughput_per_week}/wk in January`} />
                <Stat
                  label={`Service level (${d.kanban.sle_percentile}%)`}
                  value={<span data-testid="sle">{days(d.kanban.sle_days)}</span>}
                  sub={`${d.kanban.sle_percentile}% of items finish within this; January ${days(d.kanban_baseline.sle_days)}`}
                />
                <Stat label="Work in progress" value={d.kanban.wip ?? "–"} sub={`median cycle ${days(d.kanban.cycle_p50_days)}`} />
              </div>
              <ColumnTrend
                label="Sustaining items finished per week"
                color={2}
                format={(n) => n.toFixed(0)}
                points={d.kanban.weeks.map((w) => ({ label: w.label, value: w.done }))}
              />
            </Panel>
            <Panel title={`Cross-product: ${d.train} release train`} sub="12-week PIs: five two-week iterations, then an Innovation & Planning (IP) iteration. The release candidate is code complete at the end of iteration 5 and ships as soon as its gates pass.">
              <div className="hero-stats compact-stats">
                <Stat
                  label="Code complete → released"
                  value={<span data-testid="cut-to-release">{last ? `${last.days_cut_to_release} d` : "–"}</span>}
                  sub={first ? `from ${first.days_cut_to_release} d in ${first.version}; IP days spent stabilising ${last?.ip_stabilization_days} (target 0)` : ""}
                />
                <Stat
                  label="Validation docs per release"
                  value={<span data-testid="doc-hours">{last ? `${last.validation_doc_hours} h` : "–"}</span>}
                  sub={last ? `${last.validation_doc_hours_manual} h by hand · ${pct(last.evidence_automated_share, 0)} assembled by the pipeline` : ""}
                />
                <Stat label="Escaped defects" value={last?.escaped_defects ?? "–"} sub={first ? `first 30 days; ${first.escaped_defects} in ${first.version}` : ""} />
              </div>
              <p className="small muted">
                Teams merge to main daily; unfinished work ships dark behind feature flags, so a release is a decision, not a big-bang merge. The IP iteration is for innovation, inspect &amp; adapt and PI planning; stabilisation work that spills into it is SAFe&apos;s &ldquo;hardening&rdquo; failure pattern, tracked here to drive it to zero.
              </p>
            </Panel>
          </div>

          <Panel title="Releases" sub="Click a release for its promotion pipeline and validation evidence pack.">
            <table className="compact" aria-label="Releases">
              <thead>
                <tr>
                  <th>Release</th>
                  <th>Status</th>
                  <th className="num">Code complete → released</th>
                  <th className="num">IP days stabilising</th>
                  <th className="num">PI objectives</th>
                  <th className="num">Gates first pass</th>
                  <th className="num">Build → prod</th>
                  <th className="num">Escaped defects</th>
                  <th className="num">Evidence automated</th>
                  <th className="num">Validation hours</th>
                </tr>
              </thead>
              <tbody>
                {d.releases.map((r) => (
                  <tr key={r.version} className={`clickable ${r.version === version ? "selected" : ""}`} onClick={() => setVersion(r.version)}>
                    <td>
                      <button type="button" className="link" aria-pressed={r.version === version}>{r.version}</button>
                      <div className="small muted">{r.pi}</div>
                    </td>
                    <td>{STATUS[r.status]}</td>
                    <td className="num">
                      {r.cut_date.slice(5)} → {r.release_date.slice(5)} ({r.days_cut_to_release} d)
                      {!r.within_pi && <div className="small bad-text">after PI end</div>}
                    </td>
                    <td className={`num ${r.ip_stabilization_days > 2 ? "bad-text" : ""}`}>{r.ip_stabilization_days} d</td>
                    <td className="num">
                      {r.objectives_accepted}/{r.objectives_committed}
                      {r.stretch_accepted > 0 && <div className="small muted">+{r.stretch_accepted} stretch</div>}
                    </td>
                    <td className="num">{pct(r.first_pass_gate_rate, 0)}</td>
                    <td className="num">{hrs(r.lead_hours_build_to_prod)}</td>
                    <td className="num">{r.escaped_defects ?? "–"}</td>
                    <td className="num">{pct(r.evidence_automated_share, 0)}</td>
                    <td className="num">{r.validation_doc_hours} h</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          {rel && (
            <Panel title={`Promotion pipeline: ${rel.train} ${rel.version}`} sub="The same build artifact is promoted stage by stage; nothing is rebuilt per environment. Every gate result is kept as evidence.">
              <ol className="pipeline" aria-label="Promotion pipeline">
                {rel.stages.map((s) => (
                  <li key={s.id} className={`stage ${s.status}`}>
                    <div className="stage-head">
                      <strong>{s.name}</strong>
                      <span className="small muted">{s.hours != null ? hrs(s.hours) : "pending"}</span>
                    </div>
                    <ul>
                      {s.gates.map((g) => (
                        <li key={g.name} className={g.status}>
                          <span aria-hidden>{g.status === "passed" ? "✓" : "○"}</span> {g.name}
                          {g.status === "passed" && g.attempts > 1 && <span className="small muted"> (2nd run)</span>}
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            </Panel>
          )}

          {d.readiness && <ReadinessPanel r={d.readiness} />}

          {rel && <EvidencePanel version={rel.version} />}
        </>
      )}
    </section>
  );
}

function ReadinessPanel({ r }: { r: Readiness }) {
  return (
    <Panel title={`Release readiness: ${r.release}`} sub={`Planned release ${r.release_date}. Blocked if any check is blocked; ready when every check is green.`}>
      <p>
        <span className={`pill decision ${r.decision.replace(" ", "-")}`} data-testid="decision">{r.decision}</span>{" "}
        <span className="small muted">{pct(r.score, 0)} of checks green</span>
      </p>
      <table className="compact" aria-label="Readiness checks">
        <tbody>
          {r.items.map((i) => (
            <tr key={i.check}>
              <td>{i.check}</td>
              <td className="num">{i.value}</td>
              <td><span className={`pill ${i.status}`}>{i.status === "ok" ? "ok" : i.status}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function EvidencePanel({ version }: { version: string }) {
  const res = useAsync(() => release.evidence(version), [version]);
  const ev: EvidencePack | null = res.data;
  const s = ev?.summary;
  return (
    <Panel
      title={`Validation evidence pack: ${version}`}
      sub="Computerized system validation (GxP): every requirement traced to stories, reviewed pull requests, passing unit, OQ and PQ tests, and a Part 11 e-signed QA approval. Assembled by the pipeline from Jira, GitHub, CI and e-signature records."
    >
      {res.error && <p role="alert">Could not load the evidence pack: {res.error}</p>}
      {!ev && !res.error && <Loading what="evidence" />}
      {ev && s && (
        <>
          <div className="hero-stats">
            <Stat label="Requirements traced" value={<span data-testid="trace">{pct(s.trace_coverage, 0)}</span>} sub={`${s.traced_complete}/${s.requirements} · ${s.high_impact_requirements} high GxP impact`} />
            <Stat label="Pull requests reviewed" value={pct(s.reviewed_share, 0)} sub={`${s.pull_requests} PRs for ${s.stories} stories`} />
            <Stat label="Tests executed" value={s.tests_executed.toLocaleString("en-US")} sub="unit, OQ and PQ, all passing" />
            <Stat label="Approvals e-signed" value={`${s.approvals_signed}/${s.requirements}`} sub={`${s.deviations} deviations, ${s.deviations_open} open`} />
            <Stat label="Hours to assemble" value={`${s.doc_hours} h`} sub={`vs ${s.doc_hours_manual} h by hand · ${pct(s.assembled_by_pipeline, 0)} by the pipeline`} />
          </div>
          <p>
            <a className="button primary" href={release.evidenceUrl(version)} download>
              Download validation summary report (.md)
            </a>
          </p>
          <table className="compact" aria-label="Traceability matrix">
            <thead>
              <tr>
                <th>Requirement</th>
                <th>Stories</th>
                <th>Pull requests (author → reviewer · AI review)</th>
                <th className="num">Tests unit / OQ / PQ</th>
                <th>Approval</th>
                <th>Trace</th>
              </tr>
            </thead>
            <tbody>
              {ev.matrix.map((r) => (
                <tr key={r.requirement}>
                  <td>
                    <strong>{r.requirement}</strong> {r.title}
                    <div className="small muted">
                      {r.team} · <span className={`pill ${r.investment}`}>{r.investment === "new" ? "New" : "Sustaining"}</span> · GxP {r.gxp_impact}
                    </div>
                  </td>
                  <td className="small">{r.stories.join(", ") || "–"}</td>
                  <td className="small">
                    {r.pull_requests.map((p) => (
                      <div key={p.id} className="pr-line">
                        {p.id} {p.author} → {p.reviewer}
                        {p.ai_review && <span className="muted"> · AI</span>}
                      </div>
                    ))}
                  </td>
                  <td className="num">
                    {r.tests.unit}/{r.tests.oq}/{r.tests.pq} {r.tests.passed ? "✓" : "–"}
                  </td>
                  <td className="small">{r.approval ? `${r.approval.by}, ${r.approval.at.replace("T", " ")}` : "pending"}</td>
                  <td>
                    <span className={`pill ${r.trace === "complete" ? "ok" : r.trace === "gap" ? "blocked" : "warn"}`}>{r.trace}</span>
                    <div className="small muted">{r.assembled_by === "pipeline" ? "by pipeline" : "by hand"}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {ev.deviations.length > 0 && (
            <>
              <h4 className="small-title">Deviations</h4>
              <table className="compact" aria-label="Deviations">
                <tbody>
                  {ev.deviations.map((x) => (
                    <tr key={x.id}>
                      <td>{x.id}</td>
                      <td>{x.requirement}</td>
                      <td>{x.summary}</td>
                      <td>{x.resolution}</td>
                      <td>{x.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
    </Panel>
  );
}
