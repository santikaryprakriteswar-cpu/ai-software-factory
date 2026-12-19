import { createContext, useContext, type ReactNode } from "react";
import type { Meta, Option } from "../api";

export interface Filters {
  range: string;
  region: string;
  segment: string;
  visit_type: string;
  payer: string;
  condition: string;
  channel: string;
  team: string;
  lens: string;
}

export type FilterKey = keyof Filters;

export const DEFAULT_FILTERS: Filters = {
  range: "12m",
  region: "all",
  segment: "all",
  visit_type: "all",
  payer: "all",
  condition: "all",
  channel: "all",
  team: "all",
  lens: "engineering",
};

interface Ctx {
  filters: Filters;
  setFilter: (k: FilterKey, v: string) => void;
  meta: Meta | null;
}

export const FilterContext = createContext<Ctx>({
  filters: DEFAULT_FILTERS,
  setFilter: () => {},
  meta: null,
});

export const useFilters = () => useContext(FilterContext);

const FALLBACK_RANGES: Option[] = [
  { id: "30d", name: "Last 30 days" },
  { id: "90d", name: "Last quarter" },
  { id: "180d", name: "Last 6 months" },
  { id: "12m", name: "Last 12 months" },
];

const LENSES: Option[] = [
  { id: "engineering", name: "Engineering time saved" },
  { id: "business", name: "+ attributed business growth" },
];

function options(meta: Meta | null, k: FilterKey): { label: string; all?: string; items: Option[] } {
  switch (k) {
    case "range":
      return { label: "Time range", items: meta?.ranges ?? FALLBACK_RANGES };
    case "region":
      return { label: "Region", all: "All regions", items: meta?.regions ?? [] };
    case "segment":
      return { label: "Partner segment", all: "All segments", items: meta?.segments ?? [] };
    case "visit_type":
      return { label: "Visit type", all: "All visit types", items: meta?.visit_types ?? [] };
    case "payer":
      return { label: "Payment", all: "Insurance + self-pay", items: meta?.payers ?? [] };
    case "condition":
      return { label: "Condition", all: "All conditions", items: meta?.conditions ?? [] };
    case "channel":
      return { label: "Channel", all: "All channels", items: meta?.channels ?? [] };
    case "team":
      return { label: "Team", all: "All teams", items: meta?.teams ?? [] };
    case "lens":
      return { label: "Value lens", items: LENSES };
  }
}

export function FilterBar({ keys, extra }: { keys: FilterKey[]; extra?: ReactNode }) {
  const { filters, setFilter, meta } = useFilters();
  return (
    <div className="filter-bar" role="toolbar" aria-label="Filters">
      {keys.map((k) => {
        const o = options(meta, k);
        const active = filters[k] !== DEFAULT_FILTERS[k];
        return (
          <label key={k} className={`filter ${active ? "active" : ""}`}>
            <span>{o.label}</span>
            <select aria-label={o.label} value={filters[k]} onChange={(e) => setFilter(k, e.target.value)}>
              {o.all && <option value="all">{o.all}</option>}
              {o.items.map((it) => (
                <option key={it.id} value={it.id}>
                  {it.name}
                </option>
              ))}
            </select>
          </label>
        );
      })}
      {extra}
    </div>
  );
}

/** Params for API calls: only the filters a page uses. */
export function pick(filters: Filters, keys: FilterKey[]): Record<string, string> {
  return Object.fromEntries(keys.map((k) => [k, filters[k]]));
}
