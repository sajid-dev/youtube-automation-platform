import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ActionButton } from "@/components/action-button";
import { ExecutionLink } from "@/components/execution-link";
import { StatusBadge } from "@/components/status-badge";
import { formatDateTime, formatDuration, formatUsd, intParam, label } from "@/lib/format";
import { RECOVERABLE_STATUSES, videoHistory } from "@/server/queries/history";
import { executionLink, stageWorkflows } from "@/server/queries/status";

export const metadata: Metadata = { title: "Video" };
export const dynamic = "force-dynamic";

export default async function VideoPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const [history, workflows] = await Promise.all([videoHistory(id), stageWorkflows()]);
  if (!history) notFound();
  const { video, stageRuns, events, costEntries, approvals, publication } = history;

  return (
    <>
      <h1>{video.title ?? `Video ${video.id}`}</h1>
      <dl className="facts" data-testid="video-facts">
        <dt>Status</dt><dd><StatusBadge value={video.status} /> {video.current_stage ? `at ${label(video.current_stage)}` : null}</dd>
        <dt>Channel</dt><dd>{video.channel_name} ({video.channel_slug})</dd>
        <dt>Production</dt><dd>{video.production_date}, slot {video.slot_number}, {video.format}</dd>
        <dt>Spent</dt><dd>{formatUsd(video.spent_usd)} (estimate {formatUsd(video.estimated_cost_usd)})</dd>
        {video.failure_reason ? <><dt>Failure</dt><dd>{video.failure_reason}</dd></> : null}
        {video.skip_reason ? <><dt>Skipped</dt><dd>{video.skip_reason}</dd></> : null}
        {video.lease_owner ? <><dt>Lease</dt><dd>{video.lease_owner} until {formatDateTime(video.lease_expires_at)}</dd></> : null}
        {video.next_attempt_at ? <><dt>Next attempt</dt><dd>{formatDateTime(video.next_attempt_at)}</dd></> : null}
      </dl>
      <div className="actions">
        <Link href={`/videos/${video.id}/content`}>Content (script, scenes, sources)</Link>
        {video.status === "ready_for_review" ? <Link href={`/review/videos/${video.id}`}>Review and decide</Link> : null}
        {RECOVERABLE_STATUSES.has(video.status) ? (
          <>
            <ActionButton body={{ action: "retry_video", subject_id: video.id }} label="Retry" />
            <ActionButton body={{ action: "abandon_video", subject_id: video.id }} label="Abandon" secondary
              confirm="Abandon this video? It will not be produced." />
          </>
        ) : null}
      </div>

      <h2>Stage timeline</h2>
      {stageRuns.length === 0 ? <p className="muted">No stage has run yet.</p> : (
        <div className="table-wrap">
          <table data-testid="stage-runs">
            <thead><tr><th>Stage</th><th>Attempt</th><th>Status</th><th>Started</th><th>Finished</th><th>Took</th><th>Error</th><th>Cost</th><th>n8n execution</th></tr></thead>
            <tbody>
              {stageRuns.map((r) => (
                <tr key={r.id} data-stage-run-id={r.id}>
                  <td>{label(r.stage)}</td><td>{r.attempt}</td><td><StatusBadge value={r.status} /></td>
                  <td className="nowrap">{formatDateTime(r.started_at)}</td><td className="nowrap">{formatDateTime(r.finished_at)}</td>
                  <td>{formatDuration(r.started_at, r.finished_at)}</td>
                  <td>{r.error_code ? <><code>{r.error_code}</code> {r.error_message}{r.retryable === false ? " (not retryable)" : ""}</> : ""}</td>
                  <td>{formatUsd(r.cost_usd)}</td>
                  <td><ExecutionLink id={r.n8n_execution_id} href={executionLink(workflows, r.stage, r.n8n_execution_id)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Costs</h2>
      {costEntries.length === 0 ? <p className="muted">No cost entries.</p> : (
        <div className="table-wrap">
          <table data-testid="cost-entries">
            <thead><tr><th>Day</th><th>Capability</th><th>Provider</th><th>Model</th><th>Attempt</th><th>Status</th><th>Estimated</th><th>Actual</th></tr></thead>
            <tbody>
              {costEntries.map((c) => (
                <tr key={c.id} data-cost-entry-id={c.id}>
                  <td className="nowrap">{c.budget_date}</td><td>{c.capability}</td><td>{c.provider}</td><td>{c.model}</td>
                  <td>{c.attempt ?? "—"}</td><td><StatusBadge value={c.status} /></td>
                  <td>{formatUsd(c.estimated_usd)}</td><td>{formatUsd(c.actual_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Approvals</h2>
      {approvals.length === 0 ? <p className="muted">No decision yet.</p> : (
        <div className="table-wrap">
          <table data-testid="approvals">
            <thead><tr><th>Decided</th><th>Decision</th><th>Reviewer</th><th>Publish at</th><th>Synthetic media</th><th>Reason</th><th>State</th></tr></thead>
            <tbody>
              {approvals.map((a) => (
                <tr key={a.id} className={a.is_void ? "void" : undefined} data-approval-id={a.id}>
                  <td className="nowrap">{formatDateTime(a.decided_at)}</td><td>{label(a.decision)}</td><td>{a.reviewer ?? "—"}</td>
                  <td>{formatDateTime(a.publish_at)}</td><td>{a.contains_synthetic_media === null ? "—" : a.contains_synthetic_media ? "yes" : "no"}</td>
                  <td>{a.reason ?? ""}</td><td>{a.is_void ? "void (content changed)" : "valid"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Publication</h2>
      {!publication ? <p className="muted">Not uploaded.</p> : (
        <dl className="facts" data-testid="publication">
          <dt>Status</dt><dd><StatusBadge value={publication.status} /> ({publication.attempts} attempts)</dd>
          <dt>YouTube</dt><dd>{publication.youtube_url
            ? <a href={publication.youtube_url} target="_blank" rel="noreferrer noopener">{publication.youtube_video_id ?? publication.youtube_url}</a>
            : "—"}</dd>
          <dt>Privacy</dt><dd>{publication.privacy ?? "—"}</dd>
          <dt>Publish at</dt><dd>{formatDateTime(publication.publish_at)}</dd>
          <dt>Published</dt><dd>{formatDateTime(publication.published_at)}</dd>
          {publication.last_error ? <><dt>Last error</dt><dd>{publication.last_error}</dd></> : null}
        </dl>
      )}

      <h2>Events</h2>
      {events.length === 0 ? <p className="muted">No events.</p> : (
        <div className="table-wrap">
          <table data-testid="events">
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Stage</th><th>Message</th><th>n8n execution</th></tr></thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id} data-event-id={e.id}>
                  <td className="nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td>
                  <td>{e.type}</td><td>{label(e.stage)}</td><td>{e.message ?? ""}</td>
                  <td><ExecutionLink id={e.n8n_execution_id} href={e.stage ? executionLink(workflows, e.stage, e.n8n_execution_id) : null} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
