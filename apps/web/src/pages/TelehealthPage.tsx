import { api } from "../api";
import { useAsync } from "../components/useAsync";

const fmt = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

export function TelehealthPage() {
  const providers = useAsync(() => api.listProviders());
  const appts = useAsync(() => api.listAppointments());
  const nameOf = (id: number) => providers.data?.find((p) => p.id === id)?.name ?? `#${id}`;

  return (
    <section>
      <h2>Telehealth schedule</h2>
      {(providers.error || appts.error) && (
        <p role="alert">Could not load schedule: {providers.error ?? appts.error}</p>
      )}
      <table>
        <thead>
          <tr>
            <th>Provider</th>
            <th>Start</th>
            <th>End</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {(appts.data ?? []).map((a) => (
            <tr key={a.id}>
              <td>{nameOf(a.provider_id)}</td>
              <td>{fmt(a.start_time)}</td>
              <td>{fmt(a.end_time)}</td>
              <td>{a.status}</td>
            </tr>
          ))}
          {appts.data?.length === 0 && (
            <tr>
              <td colSpan={4}>No appointments yet.</td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}
