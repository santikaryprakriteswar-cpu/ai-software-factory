import type { ReactNode } from "react";
import type { Tier } from "../api";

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
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

export function TierBadge({ tier }: { tier: Tier | null | undefined }) {
  if (!tier) return <span className="tier tier-none">n/a</span>;
  return <span className={`tier tier-${tier}`}>{tier.toUpperCase()}</span>;
}

/** Horizontal before/after bar pair, scaled to the larger value. */
export function CompareBars({
  before,
  after,
  format,
}: {
  before: number | null;
  after: number | null;
  format: (n: number) => string;
}) {
  const max = Math.max(before ?? 0, after ?? 0) || 1;
  return (
    <div className="bars">
      <div className="bar-row">
        <span className="bar-key">Before</span>
        <span className="bar before" style={{ width: `${((before ?? 0) / max) * 100}%` }} />
        <span className="bar-val">{before == null ? "–" : format(before)}</span>
      </div>
      <div className="bar-row">
        <span className="bar-key">With AI</span>
        <span className="bar after" style={{ width: `${((after ?? 0) / max) * 100}%` }} />
        <span className="bar-val">{after == null ? "–" : format(after)}</span>
      </div>
    </div>
  );
}

export const usd = (n: number) =>
  n.toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export const pct = (n: number | null | undefined, digits = 1) =>
  n == null ? "–" : `${(n * 100).toFixed(digits)}%`;

export function fmtUnit(n: number, unit: string): string {
  switch (unit) {
    case "USD":
      return usd(n);
    case "ratio":
      return pct(n);
    case "hours":
      return n >= 48 ? `${(n / 24).toFixed(1)} d` : `${n.toFixed(1)} h`;
    case "days":
      return `${n.toFixed(1)} d`;
    default:
      return n.toFixed(1);
  }
}

export function SampleBanner() {
  return (
    <div className="banner" role="note">
      SAMPLE DATA — illustrative profile for the demo. Connect Jira, CI deploy events and incident
      tooling for measured numbers.
    </div>
  );
}
