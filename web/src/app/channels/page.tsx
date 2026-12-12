import type { Metadata } from "next";
import Link from "next/link";

import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { Empty, Page, PageHeader } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { Can } from "@/components/viewer";
import { formatBudget, formatDateTime, formatUsd } from "@/lib/format";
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
        <Page>
          <PageHeader title="Channels" />
          <Alert variant="warning">
            <AlertTitle>The production timezone is not set yet, so there is no production day.</AlertTitle>
            <p>Set the <code>timezone</code> setting (installation runbook) and reload.</p>
          </Alert>
        </Page>
      );
    }
    throw err;
  }
  const channels = await listChannels(day);

  return (
    <Page>
      {/* Registration stays in n8n (brand file uploads, Drive folders); the form asks for its own sign-in. */}
      <PageHeader title="Channels" description={<>YouTube channels, their niche and today&apos;s spend ({day}).</>}
        actions={<Can permission="manage_channels"><a className={buttonVariants()} href={registerUrl} data-testid="register-channel" target="_blank" rel="noreferrer noopener"
          title="Opens the n8n form in a new tab">Register channel (n8n form) ↗</a></Can>} />
      {channels.length === 0 ? <Empty>No channel yet. Register one with the n8n form.</Empty> : (
        <Table data-testid="channels">
            <thead>
              <tr><th>Channel</th><th>Status</th><th>Niche</th><th>Last authorization check</th><th>Allocation</th>
                <th className="num">Videos {day}</th><th className="num">Spent {day}</th></tr>
            </thead>
            <tbody>
              {channels.map((c) => (
                <tr key={c.id} data-channel-id={c.id} data-status={c.status}>
                  <td><Link className="font-medium" href={`/channels/${c.id}`}>{c.display_name}</Link> <span className="text-muted-foreground">{c.slug}</span></td>
                  <td><StatusBadge value={c.status} /></td>
                  <td>{c.niche_name ?? "—"}</td>
                  <td className="whitespace-nowrap" data-auth-ok={c.last_auth_ok === null ? "unknown" : String(c.last_auth_ok)}>
                    {c.last_auth_check_at ? <>{formatDateTime(c.last_auth_check_at)}, {c.last_auth_ok ? "ok" : "failed"}</> : "never"}
                  </td>
                  <td>weight {c.allocation_weight}{c.budget_usd === null ? "" : `, ${formatBudget(c.budget_usd, c.budget_period)}`}</td>
                  <td className="num" data-videos-today={c.videos_today}>{c.videos_today}</td>
                  <td className="num" data-spent-today={c.spent_today_usd}>{formatUsd(c.spent_today_usd)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
    </Page>
  );
}
