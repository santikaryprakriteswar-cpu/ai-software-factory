import { api, type Trial, type TrialProgress } from "../api";
import { useAsync } from "../components/useAsync";

async function loadTrials(): Promise<Array<Trial & { progress: TrialProgress }>> {
  const trials = await api.listTrials();
  return Promise.all(trials.map(async (t) => ({ ...t, progress: await api.trialProgress(t.id) })));
}

export function TrialsPage() {
  const { data, error, loading } = useAsync(loadTrials);

  return (
    <section>
      <h2>Clinical trials</h2>
      {loading && <p>Loading…</p>}
      {error && <p role="alert">Could not load trials: {error}</p>}
      <ul className="trials">
        {(data ?? []).map((t) => (
          <li key={t.id}>
            <div>
              <strong>{t.code}</strong> — {t.title}{" "}
              <small>
                (ages {t.min_age}–{t.max_age})
              </small>
            </div>
            <progress
              aria-label={`${t.code} enrollment`}
              value={t.progress.enrolled}
              max={t.progress.target}
            />
            <span>
              {t.progress.enrolled}/{t.progress.target} ({t.progress.percent}%)
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
