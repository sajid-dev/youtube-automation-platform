import type { Metadata } from "next";
import Link from "next/link";

import { SettingsForm, type SettingsField } from "@/components/settings-form";
import { EDITABLE_SETTINGS, settingsPage } from "@/server/queries/settings";

export const metadata: Metadata = { title: "Settings" };
export const dynamic = "force-dynamic";

function fieldFor(key: string, value: unknown, text: boolean | undefined): SettingsField {
  if (text || typeof value === "string") return { name: key, label: key, type: "text" };
  if (typeof value === "boolean") return { name: key, label: key, type: "bool" };
  if (typeof value === "number") return { name: key, label: key, type: "number" };
  return { name: key, label: key, type: "json" };
}

export default async function SettingsPage() {
  const { values, channels } = await settingsPage();
  return (
    <>
      <h1>Settings</h1>
      <p>
        <Link href="/settings/providers">Providers, prices and quotas</Link>. Changes apply to steps that have not
        started yet. API keys and sign-ins are entered only in the n8n credentials, never here.
      </p>
      <div className="table-wrap">
        <table data-testid="settings">
          <thead><tr><th>Setting</th><th>Value</th><th>Note</th></tr></thead>
          <tbody>
            {EDITABLE_SETTINGS.map((s) => {
              const value = values.get(s.key);
              return (
                <tr key={s.key} data-setting={s.key}>
                  <td><code>{s.key}</code></td>
                  <td><SettingsForm kind="settings" testId={`setting-${s.key}`} fields={[fieldFor(s.key, value, s.text)]}
                    initial={{ [s.key]: value }} /></td>
                  <td className="muted">{s.hint}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <h2>Daily budget per channel</h2>
      <p className="muted">Empty means no allocation of its own. Together they cannot exceed the daily cap.</p>
      {channels.length === 0 ? <p className="muted">No channels yet.</p> : (
        <div className="table-wrap">
          <table data-testid="allocations">
            <thead><tr><th>Channel</th><th>Daily budget (USD)</th></tr></thead>
            <tbody>
              {channels.map((c) => (
                <tr key={c.id} data-channel={c.slug}>
                  <td>{c.display_name}</td>
                  <td><SettingsForm kind="channel_allocation" testId={`allocation-${c.id}`} fixed={{ channel_id: c.id }}
                    fields={[{ name: "daily_budget_usd", label: `Daily budget of ${c.display_name}`, type: "number", optional: true }]}
                    initial={{ daily_budget_usd: c.daily_budget_usd }} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
