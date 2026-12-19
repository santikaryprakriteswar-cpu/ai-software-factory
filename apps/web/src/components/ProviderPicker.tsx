import { useCallback, useEffect, useState } from "react";
import { agents, type ModelChoice, type ProviderId, type ProviderInfo, type ProviderListing } from "../api";

export interface Pick {
  provider: ProviderId;
  model: string;
}

/** The provider's default model (the cheapest current one), else its first usable model. */
function defaultModel(p: ProviderInfo, allowMix: boolean): string {
  const usable = p.models.filter((m) => allowMix || m.id !== "mix");
  return usable.find((m) => m.id === p.default_model)?.id ?? usable[0]?.id ?? "";
}

/** Group a provider's models by who made them (Bedrock hosts several families). */
function byVendor(models: ModelChoice[]): [string, ModelChoice[]][] {
  const groups = new Map<string, ModelChoice[]>();
  for (const m of models) {
    const v = m.vendor ?? "";
    groups.set(v, [...(groups.get(v) ?? []), m]);
  }
  return [...groups.entries()];
}

/** Loads the providers once and keeps a valid provider + model selection. */
export function useProviderPick(opts: { allowMix?: boolean } = {}) {
  const allowMix = opts.allowMix ?? true;
  const [listing, setListing] = useState<ProviderListing | null>(null);
  const [pick, setPick] = useState<Pick | null>(null);

  const load = useCallback(
    async (refresh = false) => {
      try {
        const l = await agents.providers(refresh);
        setListing(l);
        setPick((cur) => {
          if (cur) return cur;
          const first = l.providers.find((p) => p.id === l.default && p.available) ?? l.providers.find((p) => p.available);
          const p = first ?? l.providers[0];
          return { provider: p.id, model: defaultModel(p, allowMix) };
        });
      } catch {
        setListing(null);
      }
    },
    [allowMix],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const info = listing?.providers.find((p) => p.id === pick?.provider) ?? null;
  return { listing, pick, setPick, info, reload: () => load(true), allowMix };
}

export function ProviderPicker({
  state,
  compact,
}: {
  state: ReturnType<typeof useProviderPick>;
  compact?: boolean;
}) {
  const { listing, pick, setPick, info, reload, allowMix } = state;
  if (!listing || !pick) return null;
  const models = (info?.models ?? []).filter((m) => allowMix || m.id !== "mix");
  const unavailable = listing.providers.filter((p) => !p.available);
  const ollama = listing.providers.find((p) => p.id === "ollama");

  const chooseProvider = (id: ProviderId) => {
    const p = listing.providers.find((x) => x.id === id)!;
    const keep = p.models.some((m) => m.id === pick.model && (allowMix || m.id !== "mix"));
    setPick({ provider: id, model: keep ? pick.model : defaultModel(p, allowMix) });
  };

  return (
    <div className={`provider-picker ${compact ? "compact" : ""}`}>
      <label className="filter">
        <span>Provider</span>
        <select aria-label="Provider" value={pick.provider} onChange={(e) => chooseProvider(e.target.value as ProviderId)}>
          {listing.providers.map((p) => (
            <option key={p.id} value={p.id} disabled={!p.available}>
              {p.name}
              {p.available ? "" : " (not set up)"}
            </option>
          ))}
        </select>
      </label>
      <label className="filter">
        <span>Model</span>
        <select aria-label="Model" value={pick.model} onChange={(e) => setPick({ ...pick, model: e.target.value })}>
          {models.length === 0 && <option value="">No models yet</option>}
          {byVendor(models).map(([vendor, group]) => {
            const opts = group.map((m) => (
              <option key={m.id} value={m.id}>
                {allowMix ? m.name : m.name.replace(" for every agent", "")}
                {m.id === info?.default_model ? " (default, lowest cost)" : ""}
              </option>
            ));
            return byVendor(models).length > 1 && vendor ? (
              <optgroup key={vendor} label={vendor}>
                {opts}
              </optgroup>
            ) : (
              opts
            );
          })}
        </select>
      </label>
      {!compact && (
        <div className="provider-status small">
          {info && (
            <span>
              <span className={`status-dot ${info.available ? "succeeded" : "failed"}`} aria-hidden />{" "}
              {info.name}
              {info.region ? ` · ${info.region}` : ""}
              {info.credentials ? ` · AWS credentials: ${info.credentials}` : ""}
              {pick.model !== "mix" && models.find((m) => m.id === pick.model)?.model
                ? ` · ${models.find((m) => m.id === pick.model)!.model}`
                : ""}
            </span>
          )}
          {unavailable.map((p) => (
            <span key={p.id} className="muted">
              {p.name} not set up: {p.hint}
            </span>
          ))}
          {info?.hint && info.available && <span className="muted">{info.hint}</span>}
          {ollama?.suggested && (info?.id === "ollama" || !ollama.available) && (
            <span className="muted">
              Open models for Ollama:{" "}
              {ollama.suggested.map((s, i) => (
                <span key={s.id}>
                  {i > 0 && " · "}
                  {s.installed ? `${s.name} ✓` : <code title={s.note}>{s.pull}</code>}
                </span>
              ))}
            </span>
          )}
          <button type="button" className="link" onClick={() => void reload()}>
            Check again
          </button>
        </div>
      )}
    </div>
  );
}
