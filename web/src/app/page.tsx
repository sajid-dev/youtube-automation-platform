import Link from "next/link";

import { ActionButton } from "@/components/action-button";
import { AutoRefresh } from "@/components/auto-refresh";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertTitle } from "@/components/ui/alert";
import { Empty, Page, PageHeader, Section, Stat, Stats } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { formatDateTime, formatUsd, label } from "@/lib/format";
import { overview, TimezoneMissing } from "@/server/queries/overview";

export const dynamic = "force-dynamic";

export default async function OverviewPage() {
  let data: Awaited<ReturnType<typeof overview>>;
  try {
    data = await overview();
  } catch (err) {
    if (err instanceof TimezoneMissing) {
      return (
        <Page>
          <PageHeader title="Overview" />
          <Alert variant="warning">
            <AlertTitle>The production timezone is not set yet, so there is no production day.</AlertTitle>
            <p>Set the <code>timezone</code> setting (installation runbook) and reload.</p>
          </Alert>
        </Page>
      );
    }
    throw err;
  }
  const { day, summary, budget, channels, counts, events, publications } = data;

  return (
    <Page>
      <PageHeader title="Overview" description={<>Production day {day}</>} actions={<AutoRefresh />} />
      {!data.paused ? null : (
        <Alert variant="warning" data-testid="paused-notice">
          <p>Scheduled production is paused. <Link href="/operations">Resume it on the Operations page.</Link></p>
        </Alert>
      )}
      <Stats>
        <Stat href="/videos?status=ready_for_review" label="Awaiting review" value={counts.awaiting_review} testId="awaiting-review" icon="review" tone="violet"
          detail="Videos waiting for your decision" />
        <Stat href="/monitor" label="Need attention" value={counts.needs_attention} testId="needs-attention" icon="alert" tone="orange"
          detail="Failed, quality failed or budget blocked" />
        <Stat label="Spent today" value={formatUsd(budget.day_spent_usd)} testId="day-spent" icon="money" tone="green"
          detail={<>of {formatUsd(budget.daily_cap_usd)} · {formatUsd(budget.day_reserved_usd)} reserved · {formatUsd(budget.day_remaining_usd)} left</>} />
        <Stat label="Decisions pending" value={counts.pending_niches + counts.pending_links} detail="Niches and channel links" icon="niches" tone="blue" />
      </Stats>

      <Section title={`Today (${day})`}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm" data-testid="plan">
          {summary.plan
            ? <span className="inline-flex items-center gap-2">Plan <StatusBadge value={summary.plan.status} /> {summary.plan.total_slots} slots</span>
            : <span className="text-muted-foreground">No plan for today yet.</span>}
          <span className="text-muted-foreground">·</span>
          <span className="text-muted-foreground">Videos by status:</span>
          {summary.byStatus.length === 0 ? <span className="text-muted-foreground">none</span> : summary.byStatus.map((s) => (
            <span key={s.status} className="inline-flex items-center gap-1.5 whitespace-nowrap" data-status={s.status} data-count={s.count}>
              <StatusBadge value={s.status} /> <span className="tabular-nums">{s.count}</span>
            </span>
          ))}
        </div>
        {summary.videos.length > 0 ? (
          <Table>
            <thead><tr><th>Slot</th><th>Channel</th><th>Format</th><th>Title</th><th>Status</th><th>Stage</th><th className="num">Spent</th></tr></thead>
            <tbody>
              {summary.videos.map((v) => (
                <tr key={v.id}>
                  <td>{v.slot_number}</td><td>{v.channel_slug}</td><td>{v.format}</td>
                  <td><Link href={`/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                  <td><StatusBadge value={v.status} /></td><td>{label(v.current_stage)}</td><td className="num">{formatUsd(v.spent_usd)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : null}
      </Section>

      <Section title="Spend by channel">
        {channels.length === 0 ? <Empty>No active channels yet.</Empty> : (
          <Table>
            <thead><tr><th>Channel</th><th>Status</th><th className="num">Videos today</th><th className="num">Charged today</th><th className="num">Allocation</th><th className="num">Remaining</th></tr></thead>
            <tbody>
              {channels.map((c) => (
                <tr key={c.id} data-channel={c.slug}>
                  <td className="font-medium">{c.display_name}</td><td><StatusBadge value={c.status} /></td><td className="num">{c.videos_today}</td>
                  <td className="num">{formatUsd(c.channel_charged_usd)}</td><td className="num">{formatUsd(c.channel_allocation_usd)}</td>
                  <td className="num">{formatUsd(c.channel_remaining_usd)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>

      <Section title="Recent publications">
        {publications.length === 0 ? <Empty>Nothing has been uploaded yet.</Empty> : (
          <Table data-testid="publications">
            <thead><tr><th>Video</th><th>Channel</th><th>Status</th><th>Scheduled for</th><th>Published</th><th>YouTube</th></tr></thead>
            <tbody>
              {publications.map((p) => (
                <tr key={p.video_id} data-video-id={p.video_id}>
                  <td><Link href={`/videos/${p.video_id}`}>{p.title ?? `Video ${p.video_id}`}</Link></td>
                  <td>{p.channel_slug}</td><td><StatusBadge value={p.status} /></td>
                  <td className="whitespace-nowrap">{formatDateTime(p.publish_at)}</td><td className="whitespace-nowrap">{formatDateTime(p.published_at)}</td>
                  <td>{p.youtube_url ? <a href={p.youtube_url} target="_blank" rel="noreferrer noopener">Open</a> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>

      <Section title="Niche discovery" description="Finds and scores new niches. Every recommendation waits for your review."
        actions={<ActionButton body={{ action: "run_niche_discovery" }} label="Run niche discovery"
          confirm="Start a niche discovery run now? It uses the niche discovery budget." />}>
      </Section>

      <Section title="Recent events" actions={<Link href="/events">All events</Link>}>
        {events.length === 0 ? <Empty>No events yet.</Empty> : (
          <Table>
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Channel</th><th>Video</th><th>Message</th></tr></thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id}>
                  <td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td>
                  <td><code>{e.type}</code></td><td>{e.channel_slug ?? "—"}</td>
                  <td>{e.video_id ? <Link href={`/videos/${e.video_id}`}>{e.video_id}</Link> : "—"}</td>
                  <td>{e.message ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>
    </Page>
  );
}
