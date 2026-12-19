import { useState } from "react";
import { DevOpsPage } from "./pages/DevOpsPage";
import { LogAnalyzerPage } from "./pages/LogAnalyzerPage";
import { OperationsPage } from "./pages/OperationsPage";
import { TasksPage } from "./pages/TasksPage";
import { TelehealthPage } from "./pages/TelehealthPage";
import { TrialsPage } from "./pages/TrialsPage";
import { ValuePage } from "./pages/ValuePage";

const TABS = {
  value: { label: "Business Value", Page: ValuePage },
  devops: { label: "DevOps", Page: DevOpsPage },
  operations: { label: "Operations", Page: OperationsPage },
  logs: { label: "Log Analyzer", Page: LogAnalyzerPage },
  tasks: { label: "Tasks", Page: TasksPage },
  telehealth: { label: "Telehealth", Page: TelehealthPage },
  trials: { label: "Trials", Page: TrialsPage },
} as const;
type TabKey = keyof typeof TABS;

export default function App() {
  const [tab, setTab] = useState<TabKey>("value");
  const { Page } = TABS[tab];
  return (
    <div className="app">
      <header>
        <h1>DevPulse</h1>
        <nav role="tablist">
          {(Object.keys(TABS) as TabKey[]).map((k) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>
              {TABS[k].label}
            </button>
          ))}
        </nav>
      </header>
      <main>
        <Page />
      </main>
    </div>
  );
}
