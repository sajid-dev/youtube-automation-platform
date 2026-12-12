import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ActionButton } from "@/components/action-button";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertTitle } from "@/components/ui/alert";
import { formatBudget, formatDateTime, formatUsd, intParam, label, periodNow } from "@/lib/format";
import { channelActions, channelDetail, driveFolderLink } from "@/server/queries/channels";
import { productionDay, TimezoneMissing } from "@/server/queries/overview";
import { Empty, Facts, Page, PageHeader, Section, Toolbar } from "@/components/ui/page";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Channel" };
export const dynamic = "force-dynamic";

const FORMAT_LABEL: Record<string, string> = { short: "Short", long: "long-form video" };

export default async function ChannelPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  let day: string;
  try {
    day = await productionDay();
  } catch (err) {
    if (err instanceof TimezoneMissing) {
      return (
        <Page>
          <PageHeader title="Channel" />
          <Alert variant="warning">
            <AlertTitle>The production timezone is not set yet.</AlertTitle>
            <p>Set the <code>timezone</code> setting (installation runbook) and reload.</p>
          </Alert>
        </Page>
      );
    }
    throw err;
  }
  const detail = await channelDetail(id, day);
  if (!detail) notFound();
  const { channel: c, videos, events } = detail;
  const can = channelActions(c.status);
  const folder = driveFolderLink(c.drive_root_folder_id);

  return (
    <Page>
      <PageHeader title={c.display_name} description={c.slug} />
      <Facts data-testid="channel-facts">
        <dt>Status</dt><dd data-status={c.status}><StatusBadge value={c.status} /></dd>
        <dt>Slug</dt><dd>{c.slug}</dd>
        <dt>YouTube channel</dt><dd>{c.youtube_channel_id ?? "—"}</dd>
        <dt>Authorization</dt>
        <dd data-auth-ok={c.last_auth_ok === null ? "unknown" : String(c.last_auth_ok)}>
          {c.last_auth_check_at ? <>checked {formatDateTime(c.last_auth_check_at)}, {c.last_auth_ok ? "ok" : "failed"}</> : "never checked"}
        </dd>
        <dt>Niche</dt>
        <dd>{c.niche_name ? <>{c.niche_name} ({label(c.niche_status)})</> : "—"}</dd>
        <dt>Niche-to-channel link</dt>
        <dd data-link={c.link_decision ?? "none"}>
          {c.link_decision ? <>{label(c.link_decision)}, {formatDateTime(c.link_decided_at)}</> : "not decided"}
        </dd>
        <dt>Allocation</dt>
        <dd data-budget-period={c.budget_period}>weight {c.allocation_weight}{c.budget_usd === null ? ", no channel budget" : `, ${formatBudget(c.budget_usd, c.budget_period)}`}</dd>
        <dt>Today ({day})</dt>
        <dd data-videos-today={c.videos_today} data-spent-today={c.spent_today_usd}>
          {c.videos_today} video{c.videos_today === 1 ? "" : "s"}, spent {formatUsd(c.spent_today_usd)}
        </dd>
        {c.budget_usd === null ? null : (
          <>
            <dt>Channel budget {periodNow(c.budget_period)}</dt>
            <dd data-spent-period={c.spent_period_usd}>
              spent {formatUsd(c.spent_period_usd)} of {formatUsd(c.budget_usd)}, {formatUsd(c.remaining_period_usd)} left
            </dd>
          </>
        )}
        <dt>Formats</dt><dd>{c.allowed_formats.map((f) => FORMAT_LABEL[f] ?? f).join(", ")}</dd>
        <dt>Language</dt><dd>{c.language}{c.made_for_kids ? ", made for kids" : ""}</dd>
        <dt>Drive folder</dt>
        <dd>{folder ? <a href={folder} rel="noreferrer" data-testid="drive-folder">Open in Google Drive</a>
          : (c.drive_root_folder_id ? <code>{c.drive_root_folder_id}</code> : "not created yet")}</dd>
        <dt>Adapter workflow</dt><dd>{c.adapter_workflow_id ? <code>{c.adapter_workflow_id}</code> : "—"}</dd>
      </Facts>

      <Toolbar data-testid="channel-actions">
        <ActionButton body={{ action: "verify_channel", subject_id: c.id }} label="Verify" />
        {can.pause ? (
          <ActionButton body={{ action: "pause_channel", subject_id: c.id }} label="Pause" secondary
            confirm="Pause this channel? It gets no new videos until you resume it." />
        ) : null}
        {can.resume ? <ActionButton body={{ action: "resume_channel", subject_id: c.id }} label="Resume" /> : null}
        {can.produce ? c.allowed_formats.map((f) => (
          <ActionButton key={f} body={{ action: "produce_now", subject_id: c.id, format: f }}
            label={`Produce a ${FORMAT_LABEL[f] ?? f} now`} secondary />
        )) : null}
      </Toolbar>
      <Section title="Recent videos">
      {videos.length === 0 ? <Empty>No video yet.</Empty> : (
        <Table data-testid="channel-videos">
            <thead><tr><th>Day</th><th>Slot</th><th>Format</th><th>Title</th><th>Status</th></tr></thead>
            <tbody>
              {videos.map((v) => (
                <tr key={v.id} data-video-id={v.id}>
                  <td className="whitespace-nowrap">{v.production_date}</td><td>{v.slot_number}</td><td>{v.format}</td>
                  <td><Link href={`/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                  <td><StatusBadge value={v.status} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Recent events">
      {events.length === 0 ? <Empty>No event yet.</Empty> : (
        <Table data-testid="channel-events">
            <thead><tr><th>When</th><th>Level</th><th>Type</th><th>Message</th><th>Video</th></tr></thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id} data-event-id={e.id}>
                  <td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td>
                  <td>{e.type}</td><td>{e.message}</td>
                  <td>{e.video_id ? <Link href={`/videos/${e.video_id}`}>{e.video_id}</Link> : ""}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>
    </Page>
  );
}
