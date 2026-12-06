import type { Metadata } from "next";
import Link from "next/link";

import { AutoRefresh } from "@/components/auto-refresh";
import { ExecutionLink } from "@/components/execution-link";
import { StatusBadge } from "@/components/status-badge";
import { formatDateTime, label } from "@/lib/format";
import { activeWork, executionLink, stageWorkflows } from "@/server/queries/status";

export const metadata: Metadata = { title: "Monitor" };
export const dynamic = "force-dynamic";

export default async function MonitorPage() {
  const [{ running, leases, failures }, workflows] = await Promise.all([activeWork(), stageWorkflows()]);
  return (
    <>
      <div className="page-head"><h1>Monitor</h1><AutoRefresh /></div>
      <p className="muted">Current state from the database at {formatDateTime(new Date())}.</p>

      <h2>Running and waiting stages</h2>
      {running.length === 0 ? <p className="muted">Nothing is running.</p> : (
        <div className="table-wrap">
          <table data-testid="running">
            <thead><tr><th>Video</th><th>Channel</th><th>Stage</th><th>Attempt</th><th>Status</th><th>Started</th><th>Next poll</th><th>n8n execution</th></tr></thead>
            <tbody>
              {running.map((r) => (
                <tr key={r.stage_run_id} data-stage-run-id={r.stage_run_id}>
                  <td><Link href={`/videos/${r.video_id}`}>{r.title ?? `Video ${r.video_id}`}</Link></td><td>{r.channel_slug}</td>
                  <td>{label(r.stage)}</td><td>{r.attempt}</td><td><StatusBadge value={r.status} /></td>
                  <td className="nowrap">{formatDateTime(r.started_at)}</td><td className="nowrap">{formatDateTime(r.poll_after)}</td>
                  <td><ExecutionLink id={r.n8n_execution_id} href={executionLink(workflows, r.stage, r.n8n_execution_id)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Held leases</h2>
      {leases.length === 0 ? <p className="muted">No video is leased.</p> : (
        <div className="table-wrap">
          <table data-testid="leases">
            <thead><tr><th>Video</th><th>Channel</th><th>Status</th><th>Stage</th><th>Held by</th><th>Expires</th></tr></thead>
            <tbody>
              {leases.map((l) => (
                <tr key={l.video_id} data-video-id={l.video_id}>
                  <td><Link href={`/videos/${l.video_id}`}>{l.title ?? `Video ${l.video_id}`}</Link></td><td>{l.channel_slug}</td>
                  <td><StatusBadge value={l.status} /></td><td>{label(l.current_stage)}</td><td><code>{l.lease_owner}</code></td>
                  <td className="nowrap">{formatDateTime(l.lease_expires_at)}{l.expired ? " (expired)" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Recent failures</h2>
      {failures.length === 0 ? <p className="muted">No failed stages.</p> : (
        <div className="table-wrap">
          <table data-testid="failures">
            <thead><tr><th>Finished</th><th>Video</th><th>Channel</th><th>Stage</th><th>Attempt</th><th>Error</th><th>n8n execution</th></tr></thead>
            <tbody>
              {failures.map((f) => (
                <tr key={f.stage_run_id} data-stage-run-id={f.stage_run_id}>
                  <td className="nowrap">{formatDateTime(f.finished_at)}</td>
                  <td><Link href={`/videos/${f.video_id}`}>{f.title ?? `Video ${f.video_id}`}</Link></td><td>{f.channel_slug}</td>
                  <td>{label(f.stage)}</td><td>{f.attempt}</td>
                  <td><code>{f.error_code ?? "error"}</code> {f.error_message}{f.retryable === false ? " (not retryable)" : ""}</td>
                  <td><ExecutionLink id={f.n8n_execution_id} href={executionLink(workflows, f.stage, f.n8n_execution_id)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
