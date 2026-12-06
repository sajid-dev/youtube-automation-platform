import Link from "next/link";

import { ActionButton } from "@/components/action-button";
import { AutoRefresh } from "@/components/auto-refresh";
import { StatusBadge } from "@/components/status-badge";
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
        <section className="notice">
          <h1>Overview</h1>
          <p>The production timezone is not set yet, so there is no production day. Set the <code>timezone</code> setting
            (installation runbook) and reload.</p>
        </section>
      );
    }
    throw err;
  }
  const { day, summary, budget, channels, counts, events, publications } = data;

  return (
    <>
      <div className="page-head"><h1>Overview</h1><AutoRefresh /></div>
      {!data.paused ? null : (
        <p className="notice" data-testid="paused-notice">Scheduled production is paused. <Link href="/operations">Resume it on the Operations page.</Link></p>
      )}
      <div className="cards">
        <Link className="card" href="/videos?status=ready_for_review">
          <span className="value" data-testid="awaiting-review">{counts.awaiting_review}</span>
          <span className="caption">awaiting review</span>
        </Link>
        <Link className="card" href="/monitor">
          <span className="value" data-testid="needs-attention">{counts.needs_attention}</span>
          <span className="caption">need attention (failed, quality failed, budget blocked)</span>
        </Link>
        <div className="card">
          <span className="value" data-testid="day-spent">{formatUsd(budget.day_spent_usd)}</span>
          <span className="caption">
            spent of {formatUsd(budget.daily_cap_usd)} today ({formatUsd(budget.day_reserved_usd)} reserved,
            {" "}{formatUsd(budget.day_remaining_usd)} left)
          </span>
        </div>
        <div className="card">
          <span className="value">{counts.pending_niches + counts.pending_links}</span>
          <span className="caption">niche and channel-link decisions pending</span>
        </div>
      </div>

      <h2>Today ({day})</h2>
      <p data-testid="plan">
        {summary.plan
          ? <>Plan <StatusBadge value={summary.plan.status} />, {summary.plan.total_slots} slots.</>
          : "No plan for today yet."}
        {" "}Videos by status:{" "}
        {summary.byStatus.length === 0 ? "none" : summary.byStatus.map((s) => (
          <span key={s.status} className="nowrap" data-status={s.status} data-count={s.count}>
            <StatusBadge value={s.status} /> {s.count}{" "}
          </span>
        ))}
      </p>
      {summary.videos.length > 0 ? (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Slot</th><th>Channel</th><th>Format</th><th>Title</th><th>Status</th><th>Stage</th><th>Spent</th></tr></thead>
            <tbody>
              {summary.videos.map((v) => (
                <tr key={v.id}>
                  <td>{v.slot_number}</td><td>{v.channel_slug}</td><td>{v.format}</td>
                  <td><Link href={`/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                  <td><StatusBadge value={v.status} /></td><td>{label(v.current_stage)}</td><td>{formatUsd(v.spent_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <h2>Spend by channel</h2>
      {channels.length === 0 ? <p className="muted">No active channels yet.</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Channel</th><th>Status</th><th>Videos today</th><th>Charged today</th><th>Allocation</th><th>Remaining</th></tr></thead>
            <tbody>
              {channels.map((c) => (
                <tr key={c.id} data-channel={c.slug}>
                  <td>{c.display_name}</td><td><StatusBadge value={c.status} /></td><td>{c.videos_today}</td>
                  <td>{formatUsd(c.channel_charged_usd)}</td><td>{formatUsd(c.channel_allocation_usd)}</td>
                  <td>{formatUsd(c.channel_remaining_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Recent publications</h2>
      {publications.length === 0 ? <p className="muted">Nothing has been uploaded yet.</p> : (
        <div className="table-wrap">
          <table data-testid="publications">
            <thead><tr><th>Video</th><th>Channel</th><th>Status</th><th>Scheduled for</th><th>Published</th><th>YouTube</th></tr></thead>
            <tbody>
              {publications.map((p) => (
                <tr key={p.video_id} data-video-id={p.video_id}>
                  <td><Link href={`/videos/${p.video_id}`}>{p.title ?? `Video ${p.video_id}`}</Link></td>
                  <td>{p.channel_slug}</td><td><StatusBadge value={p.status} /></td>
                  <td className="nowrap">{formatDateTime(p.publish_at)}</td><td className="nowrap">{formatDateTime(p.published_at)}</td>
                  <td>{p.youtube_url ? <a href={p.youtube_url} target="_blank" rel="noreferrer noopener">open</a> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Niche discovery</h2>
      <div className="actions">
        <ActionButton body={{ action: "run_niche_discovery" }} label="Run niche discovery"
          confirm="Start a niche discovery run now? It uses the niche discovery budget." />
      </div>

      <h2>Recent events</h2>
      {events.length === 0 ? <p className="muted">No events yet.</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Channel</th><th>Video</th><th>Message</th></tr></thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id}>
                  <td className="nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td>
                  <td>{e.type}</td><td>{e.channel_slug ?? "—"}</td>
                  <td>{e.video_id ? <Link href={`/videos/${e.video_id}`}>{e.video_id}</Link> : "—"}</td>
                  <td>{e.message ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
