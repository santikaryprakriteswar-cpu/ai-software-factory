// Lightweight SVG charts. One y-axis per chart, thin marks, hover tooltips, table views.
import { useState, type ReactNode } from "react";
import type { Milestone, Stage, ValueMonth } from "../api";

const W = 760;

export function Sparkline({ values, good, label }: { values: number[]; good: boolean; label: string }) {
  if (values.length < 2) return null;
  const w = 120;
  const h = 28;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * (w - 4) + 2, h - 3 - ((v - min) / span) * (h - 6)]);
  const last = pts[pts.length - 1];
  return (
    <svg className={`spark ${good ? "good" : "bad"}`} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`${label} trend`}>
      <polyline points={pts.map((p) => p.join(",")).join(" ")} />
      <circle cx={last[0]} cy={last[1]} r={2.5} />
    </svg>
  );
}

function niceTicks(min: number, max: number, count = 4): number[] {
  const span = max - min || 1;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? raw;
  const out = [];
  // Always end on a tick at or above max, so no mark is drawn above the plot area.
  for (let v = Math.floor(min / step) * step; ; v += step) {
    out.push(Math.round(v * 1e6) / 1e6);
    if (v >= max - step * 0.01 || out.length > 50) break;
  }
  return out;
}

function Tooltip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  return (
    <div className="tooltip" style={{ left: `${(x / W) * 100}%`, top: y }}>
      {children}
    </div>
  );
}

const KIND_LABEL: Record<Milestone["kind"], string> = {
  measure: "Measure",
  dip: "Learn",
  training: "Train",
  launch: "Launch",
};

/** Hero chart: monthly net AI value (bars) and cumulative net value (line) with milestones. */
export function JCurve({
  months,
  milestones,
  payback,
  format,
}: {
  months: ValueMonth[];
  milestones: Milestone[];
  payback: string | null;
  format: (n: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const H = 320;
  const pad = { l: 64, r: 16, t: 44, b: 34 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const vals = months.flatMap((m) => [m.net_value, m.cumulative_net, 0]);
  const ticks = niceTicks(Math.min(...vals), Math.max(...vals), 5);
  const lo = ticks[0];
  const hi = ticks[ticks.length - 1];
  const y = (v: number) => pad.t + ih - ((v - lo) / (hi - lo || 1)) * ih;
  const step = iw / Math.max(months.length, 1);
  const x = (i: number) => pad.l + step * i + step / 2;
  const bw = Math.min(28, step * 0.5);
  const line = months.map((m, i) => `${x(i)},${y(m.cumulative_net)}`).join(" ");
  const msByMonth = new Map<string, Milestone[]>();
  milestones.forEach((m) => msByMonth.set(m.month, [...(msByMonth.get(m.month) ?? []), m]));
  const msIndex = new Map(milestones.map((m, i) => [m, i + 1]));
  const pb = months.findIndex((m) => m.month === payback);
  const h = hover == null ? null : months[hover];

  return (
    <div className="chart" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="J-curve: cumulative net value of AI-assisted engineering by month">
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "zero" : "grid"} x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.l - 8} y={y(t) + 4} textAnchor="end">
              {format(t)}
            </text>
          </g>
        ))}
        {months.map((m, i) => (
          <g key={m.month} className={m.in_range ? "" : "dim"}>
            <rect
              className={m.net_value >= 0 ? "bar pos" : "bar neg"}
              x={x(i) - bw / 2}
              y={Math.min(y(m.net_value), y(0))}
              width={bw}
              height={Math.max(Math.abs(y(m.net_value) - y(0)), 1)}
              rx={3}
            />
            <text className="axis" x={x(i)} y={H - 12} textAnchor="middle">
              {m.label}
              {m.partial ? "*" : ""}
            </text>
          </g>
        ))}
        {pb >= 0 && (
          <g className="payback">
            <line x1={x(pb)} x2={x(pb)} y1={pad.t - 6} y2={pad.t + ih} />
            <text x={x(pb) + 6} y={pad.t + ih - 8}>
              Payback
            </text>
          </g>
        )}
        <polyline className="cum" points={line} />
        {months.map((m, i) => (
          <circle key={m.month} className="cum-pt" cx={x(i)} cy={y(m.cumulative_net)} r={hover === i ? 5 : 3.5} />
        ))}
        {months.map((m, i) =>
          (msByMonth.get(m.month) ?? []).map((ms, j) => (
            <g key={ms.title} className={`ms ms-${ms.kind}`} transform={`translate(${x(i) + j * 22 - ((msByMonth.get(m.month)?.length ?? 1) - 1) * 11},${pad.t - 26})`}>
              <circle r={9} />
              <text y={4} textAnchor="middle">
                {msIndex.get(ms)}
              </text>
            </g>
          )),
        )}
        {months.map((m, i) => (
          <rect
            key={m.month}
            className="hit"
            x={x(i) - step / 2}
            y={pad.t - 36}
            width={step}
            height={ih + 36}
            onMouseEnter={() => setHover(i)}
            onFocus={() => setHover(i)}
            tabIndex={0}
            aria-label={`${m.label}: net ${format(m.net_value)}, cumulative ${format(m.cumulative_net)}`}
          />
        ))}
        {hover != null && <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + ih} />}
      </svg>
      {h && (
        <Tooltip x={x(hover!)} y={40}>
          <strong>
            {h.label} {h.month.slice(0, 4)}
            {h.partial ? " (month to date)" : ""}
          </strong>
          <div>Cumulative net <b>{format(h.cumulative_net)}</b></div>
          <div>Net this month {format(h.net_value)}</div>
          <div className="muted">
            Time saved {format(h.gross_value)}
            {h.business_uplift ? ` · business ${format(h.business_uplift)}` : ""} · AI spend −{format(h.ai_spend)}
            {h.training_cost ? ` · training −${format(h.training_cost)}` : ""}
          </div>
          <div className="muted">
            {h.active_engineers} engineers active · {h.hours_saved.toFixed(0)} h saved
          </div>
          {(msByMonth.get(h.month) ?? []).map((ms) => (
            <div key={ms.title} className="tt-ms">
              {KIND_LABEL[ms.kind]}: {ms.title}
            </div>
          ))}
        </Tooltip>
      )}
      <div className="legend">
        <span><i className="sw cum" /> Cumulative net value</span>
        <span><i className="sw pos" /> Monthly net gain</span>
        <span><i className="sw neg" /> Monthly net cost</span>
        {months.some((m) => m.partial) && <span className="muted">* month to date</span>}
      </div>
      <ol className="milestones">
        {milestones.map((ms, i) => (
          <li key={ms.title} className={`ms-${ms.kind}`}>
            <span className="ms-n">{i + 1}</span>
            <div>
              <strong>
                {new Date(`${ms.month}-15T00:00:00`).toLocaleString("en-US", { month: "short" })} · {ms.title}
              </strong>
              <p>{ms.detail}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export interface SeriesPoint {
  label: string;
  value: number | null;
  dim?: boolean;
  /** Month still in progress: value projected to the full month, drawn lighter. */
  partial?: boolean;
}

/** Monthly volumes; the current month is projected from its days so far, so a half-finished
 * month does not read as a drop. Non-monthly periods are passed through unchanged. */
export function volumePoints<T extends { label: string; period?: string; days?: number | string }>(
  trend: T[],
  get: (t: T) => number,
): SeriesPoint[] {
  return trend.map((t) => {
    const v = get(t);
    const m = /^(\d{4})-(\d{2})$/.exec(String(t.period ?? ""));
    const days = Number(t.days ?? 0);
    if (!m || !days) return { label: t.label, value: v };
    const full = new Date(Number(m[1]), Number(m[2]), 0).getDate();
    return days < full
      ? { label: `${t.label}*`, value: Math.round((v * full) / days), partial: true }
      : { label: t.label, value: v };
  });
}

/** Column trend for volumes (orders, visits, encounters). */
export function ColumnTrend({
  points,
  format,
  label,
  color = 1,
}: {
  points: SeriesPoint[];
  format: (n: number) => string;
  label: string;
  color?: 1 | 2 | 3;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const H = 200;
  const pad = { l: 56, r: 8, t: 12, b: 26 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const vals = points.map((p) => p.value ?? 0);
  const ticks = niceTicks(0, Math.max(...vals, 1), 4);
  const hi = ticks[ticks.length - 1];
  const y = (v: number) => pad.t + ih - (v / (hi || 1)) * ih;
  const step = iw / Math.max(points.length, 1);
  const bw = Math.min(30, step * 0.62);
  const every = Math.ceil(points.length / 13);
  return (
    <div className="chart" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "zero" : "grid"} x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.l - 8} y={y(t) + 4} textAnchor="end">
              {format(t)}
            </text>
          </g>
        ))}
        {points.map((p, i) => {
          const cx = pad.l + step * i + step / 2;
          return (
            <g key={`${p.label}-${i}`} className={p.dim ? "dim" : ""}>
              <rect className={`col s${color} ${hover === i ? "hl" : ""} ${p.partial ? "partial" : ""}`} x={cx - bw / 2} y={y(p.value ?? 0)}
                width={bw} height={Math.max(ih - (y(p.value ?? 0) - pad.t), 0)} rx={3} />
              {i % every === 0 && (
                <text className="axis" x={cx} y={H - 8} textAnchor="middle">
                  {p.label}
                </text>
              )}
              <rect className="hit" x={cx - step / 2} y={pad.t} width={step} height={ih} onMouseEnter={() => setHover(i)} />
            </g>
          );
        })}
      </svg>
      {hover != null && points[hover].value != null && (
        <Tooltip x={pad.l + step * hover + step / 2} y={8}>
          <strong>{points[hover].label}</strong>
          <div>{format(points[hover].value!)}</div>
          {points[hover].partial && <div className="muted">projected from month to date</div>}
        </Tooltip>
      )}
      {points.some((p) => p.partial) && <p className="chart-note">* current month, projected from month to date</p>}
    </div>
  );
}

/** Single-series line with a dashed baseline reference (small multiples for DORA keys). */
export function LineTrend({
  points,
  baseline,
  format,
  label,
  invert = false,
}: {
  points: SeriesPoint[];
  baseline?: number | null;
  format: (n: number) => string;
  label: string;
  invert?: boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const w = 360;
  const H = 150;
  const pad = { l: 46, r: 10, t: 10, b: 22 };
  const iw = w - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const vals = points.map((p) => p.value).filter((v): v is number => v != null);
  if (baseline != null) vals.push(baseline);
  const ticks = niceTicks(0, Math.max(...vals, 0.0001), 3);
  const hi = ticks[ticks.length - 1];
  const y = (v: number) => pad.t + ih - (v / (hi || 1)) * ih;
  const step = iw / Math.max(points.length - 1, 1);
  const x = (i: number) => pad.l + step * i;
  const path = points
    .map((p, i) => (p.value == null ? null : `${x(i)},${y(p.value)}`))
    .filter(Boolean)
    .join(" ");
  return (
    <div className="chart small" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${w} ${H}`} role="img" aria-label={label}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "zero" : "grid"} x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.l - 6} y={y(t) + 4} textAnchor="end">
              {format(t)}
            </text>
          </g>
        ))}
        {baseline != null && <line className="baseline" x1={pad.l} x2={w - pad.r} y1={y(baseline)} y2={y(baseline)} />}
        <polyline className={`line ${invert ? "invert" : ""}`} points={path} />
        {points.map((p, i) =>
          p.value == null ? null : (
            <g key={i}>
              <circle className={`pt ${p.dim ? "dim" : ""}`} cx={x(i)} cy={y(p.value)} r={hover === i ? 4.5 : 3} />
              {(i === 0 || i === points.length - 1 || i % 3 === 0) && (
                <text className="axis" x={x(i)} y={H - 6} textAnchor="middle">
                  {p.label}
                </text>
              )}
              <rect className="hit" x={x(i) - step / 2} y={pad.t} width={step} height={ih} onMouseEnter={() => setHover(i)} />
            </g>
          ),
        )}
      </svg>
      {hover != null && points[hover].value != null && (
        <div className="tooltip" style={{ left: `${(x(hover) / w) * 100}%`, top: 4 }}>
          <strong>{points[hover].label}</strong>
          <div>{format(points[hover].value!)}</div>
          {baseline != null && <div className="muted">baseline {format(baseline)}</div>}
        </div>
      )}
    </div>
  );
}

/** Funnel: baseline (light) vs current (strong) share at each stage. */
export function Funnel({ stages, currentLabel }: { stages: Stage[]; currentLabel: string }) {
  return (
    <div className="funnel">
      <div className="legend">
        <span><i className="sw base" /> January baseline</span>
        <span><i className="sw s1" /> {currentLabel}</span>
      </div>
      {stages.map((s) => (
        <div className="funnel-row" key={s.stage}>
          <div className="funnel-label">{s.stage}</div>
          <div className="funnel-bars">
            <span className="fb base" style={{ width: `${s.baseline * 100}%` }} title={`Baseline ${(s.baseline * 100).toFixed(1)}%`} />
            <span className="fb cur" style={{ width: `${s.current * 100}%` }} title={`${currentLabel} ${(s.current * 100).toFixed(1)}%`} />
          </div>
          <div className="funnel-val">
            <b>{(s.current * 100).toFixed(1)}%</b>
            <span className="muted"> from {(s.baseline * 100).toFixed(1)}%</span>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Ranked horizontal bars with labels and values. */
export function BarList({
  rows,
  format,
  color = 1,
}: {
  rows: { name: string; value: number; note?: string }[];
  format: (n: number) => string;
  color?: 1 | 2 | 3;
}) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  const total = rows.reduce((a, r) => a + r.value, 0) || 1;
  return (
    <div className="barlist">
      {rows.map((r) => (
        <div className="bl-row" key={r.name}>
          <div className="bl-name">{r.name}</div>
          <div className="bl-track">
            <span className={`bl-bar s${color}`} style={{ width: `${(r.value / max) * 100}%` }} />
          </div>
          <div className="bl-val">
            {format(r.value)} <span className="muted">{((r.value / total) * 100).toFixed(0)}%</span>
            {r.note && <div className="muted small">{r.note}</div>}
          </div>
        </div>
      ))}
    </div>
  );
}

export function DataTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="datatable">
      <summary>Show data table</summary>
      <table>
        <thead>
          <tr>{head.map((h) => <th key={h}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** 100% stacked columns for two shares (e.g. new vs sustaining capacity) with a target line. */
export function ShareColumns({
  points,
  names,
  target,
  targetLabel,
  label,
}: {
  points: { label: string; a: number | null; dim?: boolean }[];
  names: [string, string];
  target?: number | null;
  targetLabel?: string;
  label: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const H = 220;
  const pad = { l: 46, r: 8, t: 12, b: 26 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const y = (v: number) => pad.t + ih - v * ih;
  const step = iw / Math.max(points.length, 1);
  const bw = Math.min(34, step * 0.62);
  const pc = (n: number) => `${Math.round(n * 100)}%`;
  return (
    <div className="chart" onMouseLeave={() => setHover(null)}>
      <div className="legend">
        <span><span className="sw s1" />{names[0]}</span>
        <span><span className="sw s2" />{names[1]}</span>
        {target != null && <span><span className="sw target" />{targetLabel}</span>}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line className={t === 0 ? "zero" : "grid"} x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.l - 8} y={y(t) + 4} textAnchor="end">{pc(t)}</text>
          </g>
        ))}
        {points.map((p, i) => {
          const cx = pad.l + step * i + step / 2;
          if (p.a == null) return null;
          const b = 1 - p.a;
          return (
            <g key={`${p.label}-${i}`} className={p.dim ? "dim" : ""}>
              {/* sustaining (b) sits on the baseline so its trend reads directly; 2px surface gap */}
              <rect className={`col s2 ${hover === i ? "hl" : ""}`} x={cx - bw / 2} y={y(b)} width={bw} height={Math.max(ih * b - 1, 0)} rx={3} />
              <rect className={`col s1 ${hover === i ? "hl" : ""}`} x={cx - bw / 2} y={y(1)} width={bw} height={Math.max(ih * p.a - 1, 0)} rx={3} />
              <text className="axis" x={cx} y={H - 8} textAnchor="middle">{p.label}</text>
              <rect className="hit" x={cx - step / 2} y={pad.t} width={step} height={ih} onMouseEnter={() => setHover(i)} />
            </g>
          );
        })}
        {target != null && (
          <line className="target" x1={pad.l} x2={W - pad.r} y1={y(target)} y2={y(target)} />
        )}
      </svg>
      {hover != null && points[hover].a != null && (
        <Tooltip x={pad.l + step * hover + step / 2} y={8}>
          <strong>{points[hover].label}</strong>
          <div>{names[0]}: {pc(points[hover].a!)}</div>
          <div>{names[1]}: {pc(1 - points[hover].a!)}</div>
        </Tooltip>
      )}
    </div>
  );
}

/** Two lines on one axis (new vs sustaining) for one metric; small multiple. */
export function PairTrend({
  labels,
  a,
  b,
  names,
  format,
  label,
}: {
  labels: string[];
  a: (number | null)[];
  b: (number | null)[];
  names: [string, string];
  format: (n: number) => string;
  label: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const w = 360;
  const H = 150;
  const pad = { l: 46, r: 10, t: 10, b: 22 };
  const iw = w - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const vals = [...a, ...b].filter((v): v is number => v != null);
  const ticks = niceTicks(0, Math.max(...vals, 0.0001), 3);
  const hi = ticks[ticks.length - 1];
  const y = (v: number) => pad.t + ih - (v / (hi || 1)) * ih;
  const step = iw / Math.max(labels.length - 1, 1);
  const x = (i: number) => pad.l + step * i;
  const path = (vs: (number | null)[]) =>
    vs.map((v, i) => (v == null ? null : `${x(i)},${y(v)}`)).filter(Boolean).join(" ");
  return (
    <div className="chart small" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${w} ${H}`} role="img" aria-label={label}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "zero" : "grid"} x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.l - 6} y={y(t) + 4} textAnchor="end">{format(t)}</text>
          </g>
        ))}
        <polyline className="line s1" points={path(a)} />
        <polyline className="line s2" points={path(b)} />
        {labels.map((l, i) => (
          <g key={l + i}>
            {(i === 0 || i === labels.length - 1 || i % 3 === 0) && (
              <text className="axis" x={x(i)} y={H - 6} textAnchor="middle">{l}</text>
            )}
            {hover === i && a[i] != null && <circle className="pt s1" cx={x(i)} cy={y(a[i]!)} r={4} />}
            {hover === i && b[i] != null && <circle className="pt s2" cx={x(i)} cy={y(b[i]!)} r={4} />}
            <rect className="hit" x={x(i) - step / 2} y={pad.t} width={step} height={ih} onMouseEnter={() => setHover(i)} />
          </g>
        ))}
      </svg>
      {hover != null && (
        <div className="tooltip" style={{ left: `${(x(hover) / w) * 100}%`, top: 4 }}>
          <strong>{labels[hover]}</strong>
          <div>{names[0]}: {a[hover] == null ? "–" : format(a[hover]!)}</div>
          <div>{names[1]}: {b[hover] == null ? "–" : format(b[hover]!)}</div>
        </div>
      )}
    </div>
  );
}
