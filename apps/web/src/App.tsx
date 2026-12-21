import { useCallback, useEffect, useMemo, useState, type ComponentType } from "react";
import { insights, type Meta } from "./api";
import { DEFAULT_FILTERS, FilterContext, type FilterKey, type Filters } from "./components/filters";
import { AgentTracePage } from "./pages/AgentTracePage";
import { B2BPage } from "./pages/B2BPage";
import { B2CPage } from "./pages/B2CPage";
import { CodeFlowPage } from "./pages/CodeFlowPage";
import { DeliveryPage } from "./pages/DeliveryPage";
import { InvestmentPage } from "./pages/InvestmentPage";
import { ReleaseFlowPage } from "./pages/ReleaseFlowPage";
import { SoftwareFactoryPage } from "./pages/SoftwareFactoryPage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { GovernancePage } from "./pages/GovernancePage";
import { ObservabilityPage } from "./pages/ObservabilityPage";
import { ToolingPage } from "./pages/ToolingPage";
import { UptimePage } from "./pages/UptimePage";
import { LogAnalyzerPage } from "./pages/LogAnalyzerPage";
import { OperationsPage } from "./pages/OperationsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProvidersPage } from "./pages/ProvidersPage";
import { TasksPage } from "./pages/TasksPage";
import { ValuePage } from "./pages/ValuePage";

interface Screen {
  label: string;
  Page: ComponentType;
  icon: string;
}

const NAV: { group: string; items: Record<string, Screen> }[] = [
  {
    group: "Value",
    items: {
      value: { label: "Business Value", Page: ValuePage, icon: "◆" },
      overview: { label: "Executive Overview", Page: OverviewPage, icon: "▦" },
      investment: { label: "Investment Mix", Page: InvestmentPage, icon: "◧" },
      tooling: { label: "AI Tooling", Page: ToolingPage, icon: "⚙" },
    },
  },
  {
    group: "Business",
    items: {
      b2b: { label: "Marketplace (B2B)", Page: B2BPage, icon: "⇄" },
      b2c: { label: "HelixVM (B2C)", Page: B2CPage, icon: "♥" },
      providers: { label: "Provider Network", Page: ProvidersPage, icon: "✚" },
    },
  },
  {
    group: "Software factory",
    items: {
      factory: { label: "Jira to PR", Page: SoftwareFactoryPage, icon: "⚒" },
      agents: { label: "Agent Trace", Page: AgentTracePage, icon: "⟲" },
      evaluation: { label: "Evaluation", Page: EvaluationPage, icon: "✓" },
      governance: { label: "AI Governance", Page: GovernancePage, icon: "⚖" },
      delivery: { label: "Delivery (DORA)", Page: DeliveryPage, icon: "⇡" },
      codeflow: { label: "Code Flow", Page: CodeFlowPage, icon: "⑂" },
      release: { label: "Release Flow", Page: ReleaseFlowPage, icon: "⇶" },
      uptime: { label: "Uptime", Page: UptimePage, icon: "▲" },
      observability: { label: "Observability", Page: ObservabilityPage, icon: "◉" },
      reliability: { label: "Reliability (SRE)", Page: OperationsPage, icon: "◎" },
      logs: { label: "Log Analyzer", Page: LogAnalyzerPage, icon: "≣" },
      backlog: { label: "Engineering Backlog", Page: TasksPage, icon: "☰" },
    },
  },
];
const SCREENS: Record<string, Screen> = Object.assign({}, ...NAV.map((g) => g.items));
const HOME = "value";

const fromHash = () => {
  const k = window.location.hash.replace(/^#\/?/, "");
  return k in SCREENS ? k : HOME;
};

export default function App() {
  const [screen, setScreen] = useState(fromHash);
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS);
  const [meta, setMeta] = useState<Meta | null>(null);

  useEffect(() => {
    const onHash = () => setScreen(fromHash());
    window.addEventListener("hashchange", onHash);
    insights.meta().then(setMeta, () => setMeta(null));
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const setFilter = useCallback((k: FilterKey, v: string) => setFilters((f) => ({ ...f, [k]: v })), []);
  const ctx = useMemo(() => ({ filters, setFilter, meta }), [filters, setFilter, meta]);
  const go = (k: string) => {
    setScreen(k);
    window.history.replaceState(null, "", `#/${k}`);
  };
  const { Page } = SCREENS[screen];
  const org = meta?.organization;

  return (
    <FilterContext.Provider value={ctx}>
      <div className="shell">
        <aside className="sidebar">
          <div className="brand">
            <div className="brand-mark" aria-hidden>C</div>
            <div>
              <div className="brand-name">{org?.company ?? "Cirventis"}</div>
              <div className="brand-sub">EngineeringPulse</div>
            </div>
          </div>
          <nav role="tablist" aria-label="Screens" aria-orientation="vertical">
            {NAV.map((g) => (
              <div className="nav-group" key={g.group}>
                <div className="nav-title">{g.group}</div>
                {Object.entries(g.items).map(([k, s]) => (
                  <button key={k} role="tab" aria-selected={screen === k} onClick={() => go(k)}>
                    <span className="nav-icon" aria-hidden>{s.icon}</span>
                    {s.label}
                  </button>
                ))}
              </div>
            ))}
          </nav>
          <div className="sidebar-foot">
            <span className="env-dot" aria-hidden /> {org?.environment ?? "Production"} · {org?.cloud_region ?? "Azure"}
          </div>
        </aside>
        <div className="content">
          <header className="topbar">
            <div className="crumbs">
              {org?.company ?? "Cirventis"} <span aria-hidden>/</span> <b>{SCREENS[screen].label}</b>
            </div>
            <div className="topbar-right">
              <span className="pill live">● Live</span>
              <span className="muted">{org?.b2c_brand ?? "HelixVM"} · {org?.headquarters ?? ""}</span>
            </div>
          </header>
          <main>
            <Page />
          </main>
        </div>
      </div>
    </FilterContext.Provider>
  );
}
