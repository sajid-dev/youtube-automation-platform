import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ActionButton } from "@/components/action-button";
import { ActorName } from "@/components/actor-name";
import { AutoRefresh } from "@/components/auto-refresh";
import { CompliancePanel } from "@/components/compliance-panel";
import { ExecutionLink } from "@/components/execution-link";
import { PipelineProgress } from "@/components/pipeline-progress";
import { StatusBadge } from "@/components/status-badge";
import { ViolationPanel } from "@/components/violation-panel";
import { buttonVariants } from "@/components/ui/button";
import { deciderLabel } from "@/lib/actor";
import { formatDateTime, formatDuration, formatUsd, intParam, label } from "@/lib/format";
import { isMoving } from "@/lib/progress";
import { RECOVERABLE_STATUSES, videoHistory } from "@/server/queries/history";
import { complianceChecks } from "@/server/queries/review";
import { executionLink, stageWorkflows } from "@/server/queries/status";
import { violationReports } from "@/server/queries/violations";
import { Empty, Facts, Page, PageHeader, Section, Toolbar } from "@/components/ui/page";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Video" };
export const dynamic = "force-dynamic";

export default async function VideoPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const [history, workflows, compliance, violations] = await Promise.all(
    [videoHistory(id), stageWorkflows(), complianceChecks(id), violationReports(id)]);
  if (!history) notFound();
  const { video, stageRuns, events, costEntries, approvals, publication, counts } = history;

  return (
    <Page>
      <PageHeader title={video.title ?? `Video ${video.id}`} description={<>{video.channel_name} · {video.production_date} · slot {video.slot_number} · {video.format}</>} />
      <Facts data-testid="video-facts">
        <dt>Status</dt><dd className="flex flex-wrap items-center gap-2"><StatusBadge value={video.status} /> {video.current_stage ? `at ${label(video.current_stage)}` : null}</dd>
        <dt>Channel</dt><dd>{video.channel_name} ({video.channel_slug})</dd>
        <dt>Production</dt><dd>{video.production_date}, slot {video.slot_number}, {video.format}</dd>
        <dt>Spent</dt><dd>{formatUsd(video.spent_usd)} (estimate {formatUsd(video.estimated_cost_usd)})</dd>
        {video.failure_reason ? <><dt>Failure</dt><dd>{video.failure_reason}</dd></> : null}
        {video.skip_reason ? <><dt>Skipped</dt><dd>{video.skip_reason}</dd></> : null}
        {video.lease_owner ? <><dt>Lease</dt><dd>{video.lease_owner} until {formatDateTime(video.lease_expires_at)}</dd></> : null}
        {video.next_attempt_at ? <><dt>Next attempt</dt><dd>{formatDateTime(video.next_attempt_at)}</dd></> : null}
      </Facts>
      <Toolbar>
        <Link className={buttonVariants({ variant: "outline" })} href={`/videos/${video.id}/content`}>Content (script, scenes, sources)</Link>
        {video.status === "story_review" ? <Link className={buttonVariants()} href={`/stories/${video.id}`}>Approve the story</Link> : null}
        {video.status === "ready_for_review" ? <Link className={buttonVariants()} href={`/review/videos/${video.id}`}>Review and decide</Link> : null}
        {RECOVERABLE_STATUSES.has(video.status) ? (
          <>
            <ActionButton body={{ action: "retry_video", subject_id: video.id }}
              label={video.status === "failed" && video.current_stage === "script_check" ? "Fix script" : "Retry"} />
            <ActionButton body={{ action: "abandon_video", subject_id: video.id }} label="Abandon" secondary
              confirm="Abandon this video? It will not be produced." />
          </>
        ) : null}
      </Toolbar>
      <Section title="Progress" actions={isMoving(video.status) ? <AutoRefresh seconds={10} /> : null}>
        <PipelineProgress video={video} runs={stageRuns} counts={counts} />
      </Section>

      <Section title="Stage timeline">
      {stageRuns.length === 0 ? <Empty>No stage has run yet.</Empty> : (
        <Table data-testid="stage-runs">
            <thead><tr><th>Stage</th><th>Attempt</th><th>Status</th><th>Started</th><th>Finished</th><th>Took</th><th>Error</th><th>Cost</th><th>n8n execution</th></tr></thead>
            <tbody>
              {stageRuns.map((r) => (
                <tr key={r.id} data-stage-run-id={r.id}>
                  <td>{label(r.stage)}</td><td>{r.attempt}</td><td><StatusBadge value={r.status} /></td>
                  <td className="whitespace-nowrap">{formatDateTime(r.started_at)}</td><td className="whitespace-nowrap">{formatDateTime(r.finished_at)}</td>
                  <td>{formatDuration(r.started_at, r.finished_at)}</td>
                  <td>{r.error_code ? <><code>{r.error_code}</code> {r.error_message}{r.retryable === false ? " (not retryable)" : ""}</> : ""}</td>
                  <td>{formatUsd(r.cost_usd)}</td>
                  <td><ExecutionLink id={r.n8n_execution_id} href={executionLink(workflows, r.stage, r.n8n_execution_id)} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      {compliance.length > 0 ? <CompliancePanel checks={compliance} /> : null}

      <Section title="Costs">
      {costEntries.length === 0 ? <Empty>No cost entries.</Empty> : (
        <Table data-testid="cost-entries">
            <thead><tr><th>Day</th><th>Capability</th><th>Provider</th><th>Model</th><th>Attempt</th><th>Status</th><th>Estimated</th><th>Actual</th></tr></thead>
            <tbody>
              {costEntries.map((c) => (
                <tr key={c.id} data-cost-entry-id={c.id}>
                  <td className="whitespace-nowrap">{c.budget_date}</td><td>{c.capability}</td><td>{c.provider}</td><td>{c.model}</td>
                  <td>{c.attempt ?? "—"}</td><td><StatusBadge value={c.status} /></td>
                  <td>{formatUsd(c.estimated_usd)}</td><td>{formatUsd(c.actual_usd)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Approvals">
      {approvals.length === 0 ? <Empty>No decision yet.</Empty> : (
        <Table data-testid="approvals">
            <thead><tr><th>Decided</th><th>Decision</th><th>Decided by</th><th>Publish at</th><th>Synthetic media</th><th>Reason</th><th>State</th></tr></thead>
            <tbody>
              {approvals.map((a) => (
                <tr key={a.id} className={a.is_void ? "void" : undefined} data-approval-id={a.id}>
                  <td className="whitespace-nowrap">{formatDateTime(a.decided_at)}</td><td>{label(a.decision)}</td><td data-decided-by={a.decided_by ?? undefined}>{deciderLabel(a)}</td>
                  <td>{formatDateTime(a.publish_at)}</td><td>{a.contains_synthetic_media === null ? "—" : a.contains_synthetic_media ? "yes" : "no"}</td>
                  <td>{a.reason ?? ""}</td><td>{a.is_void ? "void (content changed)" : "valid"}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Publication">
      {!publication ? <Empty>Not uploaded.</Empty> : (
        <Facts data-testid="publication">
          <dt>Status</dt><dd className="flex flex-wrap items-center gap-2"><StatusBadge value={publication.status} /> ({publication.attempts} attempts)</dd>
          <dt>YouTube</dt><dd>{publication.youtube_url
            ? <a href={publication.youtube_url} target="_blank" rel="noreferrer noopener">{publication.youtube_video_id ?? publication.youtube_url}</a>
            : "—"}</dd>
          <dt>Privacy</dt><dd>{publication.privacy ?? "—"}</dd>
          <dt>Publish at</dt><dd>{formatDateTime(publication.publish_at)}</dd>
          <dt>Published</dt><dd>{formatDateTime(publication.published_at)}</dd>
          {publication.last_error ? <><dt>Last error</dt><dd>{publication.last_error}</dd></> : null}
        </Facts>
      )}
      </Section>

      {publication?.youtube_video_id ? <ViolationPanel videoId={video.id} reports={violations} /> : null}

      <Section title="Events">
      {events.length === 0 ? <Empty>No events.</Empty> : (
        <Table data-testid="events">
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Stage</th><th>By</th><th>Message</th><th>n8n execution</th></tr></thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id} data-event-id={e.id}>
                  <td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td>
                  <td>{e.type}</td><td>{label(e.stage)}</td><td><ActorName actor={e.actor} /></td><td>{e.message ?? ""}</td>
                  <td><ExecutionLink id={e.n8n_execution_id} href={e.stage ? executionLink(workflows, e.stage, e.n8n_execution_id) : null} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>
    </Page>
  );
}
