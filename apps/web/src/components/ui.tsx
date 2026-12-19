import type { ReactNode } from "react";
import type { Kpi, KpiUnit, Tier } from "../api";
import { Sparkline } from "./charts";

export const usd = (n: number) =>
  n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export const usdShort = (n: number) => {
  const a = Math.abs(n);
  const sign = n < 0 ? "−" : "";
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(a >= 1e7 ? 1 : 2)}M`;
  if (a >= 1e3) return `${sign}$${(a / 1e3).toFixed(a >= 1e5 ? 0 : 1)}k`;
  return `${sign}$${a.toFixed(0)}`;
};

export const pct = (n: number | null | undefined, digits = 1) =>
  n == null ? "–" : `${(n * 100).toFixed(digits)}%`;

export const num = (n: number, digits = 0) =>
  n.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });

export function fmtKpi(n: number, unit: KpiUnit | string): string {
  switch (unit) {
    case "usd":
    case "USD":
      return usdShort(n);
    case "pct":
    case "ratio":
      return pct(n);
    case "hours":
      return n >= 48 ? `${(n / 24).toFixed(1)} d` : `${n.toFixed(1)} h`;
    case "minutes":
      return `${n.toFixed(0)} min`;
    case "days":
      return `${n.toFixed(1)} d`;
    case "rating":
      return `${n.toFixed(2)} ★`;
    case "count":
      return num(n);
    default:
      return n.toFixed(1);
  }
}

export function Delta({ change, improved }: { change: number | null; improved: boolean | null }) {
  if (change == null) return <span className="delta">–</span>;
  const arrow = change >= 0 ? "▲" : "▼";
  return (
    <span className={`delta ${improved ? "up" : improved === false ? "down" : ""}`}>
      {arrow} {Math.abs(change * 100).toFixed(0)}%
    </span>
  );
}

export function KpiTile({ k, baselineLabel = "Jan baseline" }: { k: Kpi; baselineLabel?: string }) {
  return (
    <div className="kpi-tile" data-testid={`kpi-${k.id}`}>
      <div className="kpi-label">{k.label}</div>
      <div className="kpi-value">{fmtKpi(k.value, k.unit)}</div>
      <div className="kpi-foot">
        <Delta change={k.change} improved={k.improved} />
        <span className="muted">
          vs {baselineLabel} {fmtKpi(k.baseline, k.unit)}
        </span>
      </div>
      <Sparkline values={k.spark} good={k.improved !== false} label={k.label} />
      {k.hint && <div className="kpi-hint">{k.hint}</div>}
    </div>
  );
}

export function Stat({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: "good" | "bad" | "neutral";
}) {
  return (
    <div className={`stat ${tone ?? ""}`}>
      <div className="kpi-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

export function TierBadge({ tier }: { tier: Tier | null | undefined }) {
  if (!tier) return <span className="tier tier-none">n/a</span>;
  return <span className={`tier tier-${tier}`}>{tier.toUpperCase()}</span>;
}

export function Panel({
  title,
  sub,
  children,
  actions,
  className,
}: {
  title: ReactNode;
  sub?: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className ?? ""}`}>
      <header className="panel-head">
        <div>
          <h3>{title}</h3>
          {sub && <p className="panel-sub">{sub}</p>}
        </div>
        {actions}
      </header>
      {children}
    </section>
  );
}

export function PageHeader({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h2>{title}</h2>
        {sub && <p className="page-sub">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return <p className="muted">Loading {what}…</p>;
}

export const monthName = (key: string | null | undefined) =>
  key ? new Date(`${key}-15T00:00:00`).toLocaleString("en-US", { month: "long", year: "numeric" }) : "–";
