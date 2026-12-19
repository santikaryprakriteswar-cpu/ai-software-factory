import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import {
  evals,
  type EvalCaseTrace,
  type EvalDataset,
  type EvalDatasetSummary,
  type EvalFieldScore,
  type EvalMetrics,
  type EvalRunDetail,
  type EvalRunInfo,
  type LeaderRow,
} from "../api";
import { ProviderPicker, useProviderPick } from "../components/ProviderPicker";
import { Loading, PageHeader, Panel, Stat } from "../components/ui";

const pct = (v: number | null | undefined) => (v == null ? "–" : `${(v * 100).toFixed(0)}%`);
const dec = (v: number | null | undefined) => (v == null ? "–" : v.toFixed(2));
const usd = (v: number) => `$${v.toFixed(4)}`;
const ms = (v: number | null | undefined) => (v == null ? "–" : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`);
const fmt = (v: unknown) => (v == null ? "–" : Array.isArray(v) ? (v.length ? v.join(", ") : "(none)") : String(v));
const live = (s: string) => s === "queued" || s === "running";

const METHOD: [string, string][] = [
  ["Precision", "Of everything the agent flagged, how much was real. Low precision = false alarms."],
  ["Recall", "Of everything real, how much the agent caught. Low recall = misses."],
  ["F1", "Balance of precision and recall (harmonic mean)."],
  ["Specificity", "Of the negatives, how many the agent correctly left alone. Measures alarm fatigue."],
  ["Kappa", "Agreement with the golden labels beyond chance (Cohen's κ). Above 0.8 is strong."],
];

export function EvaluationPage() {
  const [list, setList] = useState<EvalDatasetSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [dataset, setDataset] = useState<EvalDataset | null>(null);
  const [runs, setRuns] = useState<EvalRunInfo[]>([]);
  const [runId, setRunId] = useState<number | null>(null);
  const [detail, setDetail] = useState<EvalRunDetail | null>(null);
  const [board, setBoard] = useState<LeaderRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const picker = useProviderPick();

  const refresh = useCallback(async () => {
    try {
      const [r, b] = await Promise.all([evals.runs(), evals.leaderboard()]);
      setRuns(r);
      setBoard(b.rows);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    evals.datasets().then(
      (d) => {
        setList(d.datasets);
        setSelected((cur) => cur ?? d.datasets[0]?.id ?? null);
      },
      (e) => setError(String(e)),
    );
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!selected) return;
    setDataset(null);
    evals.dataset(selected).then(setDataset, (e) => setError(String(e)));
  }, [selected]);

  const datasetRuns = useMemo(() => runs.filter((r) => r.dataset === selected), [runs, selected]);
  useEffect(() => {
    setRunId(datasetRuns[0]?.id ?? null);
  }, [selected, datasetRuns.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // Load the selected run; poll while it runs.
  useEffect(() => {
    if (runId == null) {
      setDetail(null);
      return;
    }
    let stop = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const d = await evals.run(runId);
        if (stop) return;
        setDetail(d);
        if (live(d.status)) timer = setTimeout(tick, 1500);
        else void refresh();
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : String(e));
      }
    };
    void tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [runId, refresh]);

  const start = async (which: string) => {
    if (!picker.pick) return;
    setBusy(true);
    setError(null);
    try {
      const r = await evals.start(which, picker.pick.provider, picker.pick.model);
      await refresh();
      if (which !== "all") setRunId(r.runs[0]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const ready = picker.info?.available ?? false;
  const current = list?.find((d) => d.id === selected);

  return (
    <section>
      <PageHeader
        title="Evaluation: golden datasets"
        sub="Every agent is graded against versioned golden datasets built from real Cirventis and HelixVM work. Each answer is traced: the prompt, the model's answer, the expected answer and why it scored as it did."
      />
      {error && (
        <p role="alert" className="banner bad">
          {error}
        </p>
      )}

      <Panel title="How a case is scored" sub="Each dataset names its positive class. Errors and timeouts count as wrong answers; nothing is dropped.">
        <dl className="method-grid">
          {METHOD.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </Panel>

      {!list ? (
        <Loading what="datasets" />
      ) : (
        <div className="dataset-grid" role="list" aria-label="Golden datasets">
          {list.map((d) => {
            const best = board.filter((b) => b.dataset === d.id).sort((a, b) => (b.f1 ?? 0) - (a.f1 ?? 0))[0];
            return (
              <button
                key={d.id}
                type="button"
                role="listitem"
                className={`dataset-card ${d.id === selected ? "active" : ""}`}
                onClick={() => setSelected(d.id)}
                aria-pressed={d.id === selected}
              >
                <span className="muted small">{d.agent}</span>
                <strong>{d.title}</strong>
                <span className="small">
                  {d.cases} cases · positive: {d.positive ?? (d.task === "multilabel" ? "missing / uncovered" : "–")}
                </span>
                <span className="small muted">
                  v{d.version} · {d.hash}
                </span>
                <span className="small">{best ? `Best F1 ${dec(best.f1)} (${best.model_name})` : "Not run yet"}</span>
              </button>
            );
          })}
        </div>
      )}

      {current && (
        <div className="eval-layout">
          <Panel
            title={`Golden cases: ${current.title}`}
            sub={
              <>
                {current.description} Source of truth: <code>{current.file}</code> (version {current.version}, hash {current.hash}).
              </>
            }
          >
            {!dataset ? <Loading what="cases" /> : <GoldenCases dataset={dataset} />}
          </Panel>

          <div className="eval-side">
            <Panel title="Run an evaluation" sub="One model answers every case; scoring is deterministic against the golden answers.">
              <ProviderPicker state={picker} />
              <div className="eval-actions">
                <button type="button" className="primary" disabled={!ready || busy} onClick={() => void start(current.id)}>
                  Evaluate on {current.title}
                </button>
                <button type="button" disabled={!ready || busy} onClick={() => void start("all")}>
                  Evaluate on all {list?.length} datasets
                </button>
              </div>
            </Panel>
            <Panel title="Runs on this dataset">
              {datasetRuns.length === 0 ? (
                <p className="muted small">No runs yet.</p>
              ) : (
                <ul className="run-list compact">
                  {datasetRuns.map((r) => (
                    <li key={r.id}>
                      <button type="button" className={r.id === runId ? "active" : ""} onClick={() => setRunId(r.id)}>
                        <span className={`status-dot ${r.status}`} aria-hidden /> #{r.id} {r.provider_name} · {r.model_name}
                        <span className="muted small">
                          {live(r.status) ? `${r.cases_done}/${r.cases_total} cases` : r.status === "failed" ? "failed" : `F1 ${dec(r.metrics.f1)}`}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>
        </div>
      )}

      {detail && dataset && detail.dataset === dataset.id && <RunResult run={detail} dataset={dataset} />}

      <Leaderboard rows={board} datasets={list ?? []} onOpen={(r) => {
        setSelected(r.dataset);
        setRunId(r.run_id);
      }} />
    </section>
  );
}

function GoldenCases({ dataset }: { dataset: EvalDataset }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <details className="small">
        <summary>Instructions given to the agent</summary>
        <pre className="trace-pre">{dataset.instructions}</pre>
      </details>
      <table className="compact golden">
        <thead>
          <tr>
            <th>Case</th>
            <th>Title</th>
            {dataset.fields.map((f) => (
              <th key={f.name}>Expected {f.name}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {dataset.cases.map((c) => (
            <Fragment key={c.id}>
              <tr className="clickable" onClick={() => setOpen(open === c.id ? null : c.id)}>
                <td>
                  <button type="button" className="link" aria-expanded={open === c.id}>
                    {c.id}
                  </button>
                  <div className="muted small">{c.ref}</div>
                </td>
                <td>{c.title}</td>
                {dataset.fields.map((f) => (
                  <td key={f.name}>{fmt(c.expected[f.name])}</td>
                ))}
              </tr>
              {open === c.id && (
                <tr key={`${c.id}-detail`} className="case-detail">
                  <td colSpan={2 + dataset.fields.length}>
                    <p className="small">
                      <strong>Why this is the golden answer:</strong> {c.rationale}
                    </p>
                    <pre className="trace-pre">{c.input}</pre>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Confusion({ m, positive }: { m: EvalMetrics; positive: string | null | undefined }) {
  const pos = positive ?? "positive";
  return (
    <table className="confusion" aria-label="Confusion matrix">
      <thead>
        <tr>
          <th />
          <th>Agent said {pos}</th>
          <th>Agent said not {pos}</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <th>Truth: {pos}</th>
          <td className="good">TP {m.tp ?? 0}</td>
          <td className="bad">FN {m.fn ?? 0}</td>
        </tr>
        <tr>
          <th>Truth: not {pos}</th>
          <td className="bad">FP {m.fp ?? 0}</td>
          <td className="good">TN {m.tn ?? 0}</td>
        </tr>
      </tbody>
    </table>
  );
}

function RunResult({ run, dataset }: { run: EvalRunDetail; dataset: EvalDataset }) {
  const [open, setOpen] = useState<string | null>(null);
  const m = run.metrics;
  const primary = dataset.fields.find((f) => f.primary)!;
  const pos = primary.type === "multilabel" ? `${primary.name} label` : primary.positive;
  return (
    <Panel
      title={
        <>
          <span className={`status-dot ${run.status}`} aria-hidden /> Eval run #{run.id}: {dataset.title}
        </>
      }
      sub={`${run.provider_name} · ${run.model_name} (${run.model}) · dataset ${run.dataset_version} · ${new Date(run.started_at).toLocaleString()}`}
      className="hero"
    >
      {live(run.status) && (
        <p role="status" className="small">
          Grading… {run.cases_done} of {run.cases_total} cases done.
        </p>
      )}
      {run.error && (
        <p role="alert" className="banner bad">
          {run.error}
        </p>
      )}
      {run.status === "succeeded" && (
        <div className="eval-metrics">
          <div className="hero-stats compact">
            <Stat label="Precision" value={pct(m.precision)} sub={`${m.tp}/${(m.tp ?? 0) + (m.fp ?? 0)} flagged were real`} />
            <Stat label="Recall" value={pct(m.recall)} sub={`${m.tp}/${(m.tp ?? 0) + (m.fn ?? 0)} real ones caught`} />
            <Stat label="F1" value={dec(m.f1)} />
            <Stat label="Specificity" value={pct(m.specificity)} sub={`${m.tn}/${(m.tn ?? 0) + (m.fp ?? 0)} negatives left alone`} />
            <Stat label="Kappa" value={dec(m.kappa)} sub="agreement beyond chance" />
            <Stat label="Cases fully right" value={`${m.cases_correct}/${m.cases}`} sub={`${m.errors ?? 0} errors · ${ms(m.avg_latency_ms)} avg · ${usd(run.cost_usd)}`} />
          </div>
          <div>
            <Confusion m={m} positive={pos} />
            <p className="small muted">Counted per {m.unit === "label decisions" ? "case × label" : "case"}.</p>
            {Object.entries(m.secondary ?? {}).map(([k, s]) => (
              <p key={k} className="small">
                <strong>{k}</strong>: {s.correct}/{s.scored} right ({pct(s.accuracy)}). {s.help}
              </p>
            ))}
          </div>
        </div>
      )}
      <h4>Case by case (open a row for the full trace)</h4>
      <table className="compact eval-cases">
        <thead>
          <tr>
            <th>Case</th>
            <th>Expected</th>
            <th>Agent answered</th>
            <th>Outcome</th>
            <th className="num">Latency</th>
            <th className="num">Cost</th>
          </tr>
        </thead>
        <tbody>
          {run.cases.map((c) => {
            const f = c.scoring.fields?.[primary.name];
            return (
              <Fragment key={c.case_id}>
                <tr className="clickable" onClick={() => setOpen(open === c.case_id ? null : c.case_id)}>
                  <td>
                    <button type="button" className="link" aria-expanded={open === c.case_id}>
                      {c.case_id}
                    </button>
                  </td>
                  <td>{fmt(c.expected[primary.name])}</td>
                  <td>{c.status === "error" ? <span className="bad-text">error</span> : fmt(c.answer[primary.name])}</td>
                  <td>
                    <Outcome f={f} ok={c.correct} />
                  </td>
                  <td className="num">{ms(c.latency_ms)}</td>
                  <td className="num">{usd(c.cost_usd)}</td>
                </tr>
                {open === c.case_id && (
                  <tr key={`${c.case_id}-trace`} className="case-detail">
                    <td colSpan={6}>
                      <CaseTrace c={c} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}

function Outcome({ f, ok }: { f?: EvalFieldScore; ok: boolean }) {
  if (f?.outcome) return <span className={`outcome ${f.outcome}`}>{f.outcome}</span>;
  return <span className={`outcome ${ok ? "TP" : "FN"}`}>{ok ? "right" : "wrong"}</span>;
}

function CaseTrace({ c }: { c: EvalCaseTrace }) {
  const system = c.prompt.find((p) => p.role === "system");
  const user = c.prompt.find((p) => p.role === "human" || p.role === "user");
  return (
    <div className="case-trace">
      <h5>How it was scored</h5>
      <ul className="small">
        {Object.entries(c.scoring.fields ?? {}).map(([name, f]) => (
          <li key={name}>
            <strong>{name}</strong>: expected {fmt(f.expected)}, answered {fmt(f.got)}. {f.why}
          </li>
        ))}
      </ul>
      {c.error && <p className="banner bad small">{c.error}</p>}
      <h5>Agent's answer</h5>
      <pre className="trace-pre">{JSON.stringify(c.answer, null, 2)}</pre>
      <details>
        <summary className="small">Prompt sent ({c.tokens_in} tokens in, {c.tokens_out} out)</summary>
        {system && <pre className="trace-pre">{system.content}</pre>}
        {user && <pre className="trace-pre">{user.content}</pre>}
      </details>
      {c.raw && (
        <details>
          <summary className="small">Raw model output</summary>
          <pre className="trace-pre">{c.raw}</pre>
        </details>
      )}
    </div>
  );
}

function Leaderboard({
  rows,
  datasets,
  onOpen,
}: {
  rows: LeaderRow[];
  datasets: EvalDatasetSummary[];
  onOpen: (r: LeaderRow) => void;
}) {
  const title = (id: string) => datasets.find((d) => d.id === id)?.title ?? id;
  return (
    <Panel title="Leaderboard" sub="Latest finished run per dataset, provider and model. Best F1 first within each dataset.">
      {rows.length === 0 ? (
        <p className="muted small">No evaluations yet. Pick a dataset and a model above and run one.</p>
      ) : (
        <table className="compact leaderboard">
          <thead>
            <tr>
              <th>Dataset</th>
              <th>Provider</th>
              <th>Model</th>
              <th className="num">Precision</th>
              <th className="num">Recall</th>
              <th className="num">F1</th>
              <th className="num">Specificity</th>
              <th className="num">Kappa</th>
              <th className="num">Errors</th>
              <th className="num">Latency</th>
              <th className="num">Cost</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.run_id} className="clickable" onClick={() => onOpen(r)}>
                <td>{title(r.dataset)}</td>
                <td>
                  <span className={`prov-badge ${r.provider}`}>{r.provider_name}</span>
                </td>
                <td>{r.model_name}</td>
                <td className="num">{pct(r.precision)}</td>
                <td className="num">{pct(r.recall)}</td>
                <td className="num">{dec(r.f1)}</td>
                <td className="num">{pct(r.specificity)}</td>
                <td className="num">{dec(r.kappa)}</td>
                <td className="num">{r.errors ?? 0}</td>
                <td className="num">{ms(r.avg_latency_ms)}</td>
                <td className="num">{usd(r.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
