import type { Metadata } from "next";
import Link from "next/link";

import { StatusBadge } from "@/components/status-badge";
import { formatDateTime, formatUsd } from "@/lib/format";
import { config } from "@/server/config";
import { listChannels, onboardingFormUrl } from "@/server/queries/channels";
import { productionDay, TimezoneMissing } from "@/server/queries/overview";

export const metadata: Metadata = { title: "Channels" };
export const dynamic = "force-dynamic";

export default async function ChannelsPage() {
  const registerUrl = onboardingFormUrl(config().N8N_EDITOR_URL);
  let day: string;
  try {
    day = await productionDay();
  } catch (err) {
    if (err instanceof TimezoneMissing) {
      return (
        <section className="notice">
          <h1>Channels</h1>
          <p>The production timezone is not set yet, so there is no production day. Set the <code>timezone</code> setting
            (installation runbook) and reload.</p>
        </section>
      );
    }
    throw err;
  }
  const channels = await listChannels(day);

  return (
    <>
      <h1>Channels</h1>
      <div className="actions">
        {/* Registration stays in n8n (brand file uploads, Drive folders); the form asks for its own sign-in. */}
        <a href={registerUrl} data-testid="register-channel" rel="noreferrer">Register channel (n8n form)</a>
      </div>
      {channels.length === 0 ? <p className="muted">No channel yet. Register one with the n8n form.</p> : (
        <div className="table-wrap">
          <table data-testid="channels">
            <thead>
              <tr><th>Channel</th><th>Status</th><th>Niche</th><th>Last authorization check</th><th>Allocation</th>
                <th>Videos {day}</th><th>Spent {day}</th></tr>
            </thead>
            <tbody>
              {channels.map((c) => (
                <tr key={c.id} data-channel-id={c.id} data-status={c.status}>
                  <td><Link href={`/channels/${c.id}`}>{c.display_name}</Link> <span className="muted">{c.slug}</span></td>
                  <td><StatusBadge value={c.status} /></td>
                  <td>{c.niche_name ?? "—"}</td>
                  <td className="nowrap" data-auth-ok={c.last_auth_ok === null ? "unknown" : String(c.last_auth_ok)}>
                    {c.last_auth_check_at ? <>{formatDateTime(c.last_auth_check_at)}, {c.last_auth_ok ? "ok" : "failed"}</> : "never"}
                  </td>
                  <td>weight {c.allocation_weight}{c.daily_budget_usd === null ? "" : `, ${formatUsd(c.daily_budget_usd)} a day`}</td>
                  <td data-videos-today={c.videos_today}>{c.videos_today}</td>
                  <td data-spent-today={c.spent_today_usd}>{formatUsd(c.spent_today_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
