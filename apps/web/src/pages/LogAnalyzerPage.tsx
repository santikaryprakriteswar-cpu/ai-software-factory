import { useState } from "react";
import { ProviderPicker, useProviderPick } from "../components/ProviderPicker";
import { ops, type LogAnalysis } from "../api";
import { PageHeader } from "../components/ui";
import { useAsync } from "../components/useAsync";

export function LogAnalyzerPage() {
  const [level, setLevel] = useState("");
  const [q, setQ] = useState("");
  const [windowS, setWindowS] = useState(900);
  const logs = useAsync(() => ops.logs({ window_s: windowS, level, q, limit: 100 }), [windowS, level, q]);
  const [analysis, setAnalysis] = useState<LogAnalysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const picker = useProviderPick({ allowMix: false });

  async function analyze() {
    setAnalyzing(true);
    setErr(null);
    try {
      setAnalysis(await ops.analyze(windowS, true, picker.pick?.provider, picker.pick?.model));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setAnalyzing(false);
    }
  }

  return (
    <section>
      <PageHeader title="Log analyzer" sub="Structured request logs, automatic error clustering and a Claude incident read-out.">
        <ProviderPicker state={picker} compact />
        <button className="primary" onClick={analyze} disabled={analyzing}>
          {analyzing ? "Analyzing…" : "Analyze with AI"}
        </button>
      </PageHeader>
      {err && <p role="alert">Analysis failed: {err}</p>}

      {analysis && (
        <div className="analysis">
          <p><strong>Hypothesis:</strong> {analysis.hypothesis}</p>
          {analysis.findings.length > 0 && (
            <ul className="findings">
              {analysis.findings.map((f, i) => (
                <li key={i} className={`sev-${f.severity}`}>
                  <strong>{f.severity.toUpperCase()}</strong> {f.title}
                  <div className="muted">{f.evidence}</div>
                </li>
              ))}
            </ul>
          )}
          <div className="ai-box">
            <strong>
              Claude read-out
              {analysis.ai.model && (
                <span className="muted small">
                  {" "}
                  · {analysis.ai.provider === "bedrock" ? "Amazon Bedrock" : "Anthropic API"} · {analysis.ai.model}
                </span>
              )}
            </strong>
            {analysis.ai.enabled ? (
              <pre>{analysis.ai.error ?? analysis.ai.text}</pre>
            ) : (
              <p className="muted">{analysis.ai.text}</p>
            )}
          </div>
        </div>
      )}

      <div className="filter-bar">
        <select aria-label="Level" value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">All levels</option>
          <option value="error">Errors</option>
          <option value="warn">Warnings</option>
          <option value="info">Info</option>
        </select>
        <select aria-label="Window" value={windowS} onChange={(e) => setWindowS(Number(e.target.value))}>
          <option value={300}>5 min</option>
          <option value={900}>15 min</option>
          <option value={3600}>1 hour</option>
          <option value={86400}>24 hours</option>
        </select>
        <input aria-label="Search logs" placeholder="Search route, request id, error…" value={q}
          onChange={(e) => setQ(e.target.value)} />
        <button onClick={() => logs.reload()}>Refresh</button>
      </div>
      {logs.error && <p role="alert">Could not load logs: {logs.error}</p>}
      <p className="muted">{logs.data?.count ?? 0} matching entries (showing latest 100)</p>
      <table className="logs compact">
        <thead>
          <tr><th>Time (UTC)</th><th>Level</th><th>Request</th><th>Status</th><th>ms</th><th>Detail</th></tr>
        </thead>
        <tbody>
          {(logs.data?.logs ?? []).map((l) => (
            <tr key={l.request_id} className={`lvl-${l.level}`}>
              <td>{l.time.slice(11, 19)}</td>
              <td>{l.level}</td>
              <td>{l.method} {l.route}</td>
              <td>{l.status}</td>
              <td>{l.ms}</td>
              <td title={l.request_id}>{l.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
