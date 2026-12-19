import { useCallback, useEffect, useState } from "react";
import { agents, type ProviderId, type ProviderListing } from "../api";

export interface Pick {
  provider: ProviderId;
  model: string;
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
          const provider = (first ?? l.providers[0]).id;
          const models = l.providers.find((p) => p.id === provider)!.models.filter((m) => allowMix || m.id !== "mix");
          return { provider, model: models[0]?.id ?? "mix" };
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

  const chooseProvider = (id: ProviderId) => {
    const p = listing.providers.find((x) => x.id === id)!;
    const keep = p.models.some((m) => m.id === pick.model && (allowMix || m.id !== "mix"));
    const first = p.models.find((m) => allowMix || m.id !== "mix");
    setPick({ provider: id, model: keep ? pick.model : (first?.id ?? "mix") });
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
          {models.map((m) => (
            <option key={m.id} value={m.id}>
              {allowMix ? m.name : m.name.replace(" for every agent", "")}
            </option>
          ))}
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
          <button type="button" className="link" onClick={() => void reload()}>
            Check again
          </button>
        </div>
      )}
    </div>
  );
}
