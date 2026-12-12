import type { Metadata } from "next";
import Link from "next/link";

import { AutoRefresh } from "@/components/auto-refresh";
import { ExecutionLink } from "@/components/execution-link";
import { StatusBadge } from "@/components/status-badge";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { formatDateTime, label } from "@/lib/format";
import { activeWork, executionLink, stageWorkflows } from "@/server/queries/status";

export const metadata: Metadata = { title: "Monitor" };
export const dynamic = "force-dynamic";

export default async function MonitorPage() {
  const [{ running, leases, failures }, workflows] = await Promise.all([activeWork(), stageWorkflows()]);
  return (
    <Page>
      <PageHeader title="Monitor" description={<>Current state from the database at {formatDateTime(new Date())}.</>} actions={<AutoRefresh />} />

      <Section title="Running and waiting stages">
      {running.length === 0 ? <Empty>Nothing is running.</Empty> : (
        <Table data-testid="running">
            <thead><tr><th>Video</th><th>Channel</th><th>Stage</th><th className="num">Attempt</th><th>Status</th><th>Started</th><th>Next poll</th><th>n8n execution</th></tr></thead>
            <tbody>
              {running.map((r) => (
                <tr key={r.stage_run_id} data-stage-run-id={r.stage_run_id}>
                  <td><Link href={`/videos/${r.video_id}`}>{r.title ?? `Video ${r.video_id}`}</Link></td><td>{r.channel_slug}</td>
                  <td>{label(r.stage)}</td><td className="num">{r.attempt}</td><td><StatusBadge value={r.status} /></td>
                  <td className="whitespace-nowrap">{formatDateTime(r.started_at)}</td><td className="whitespace-nowrap">{formatDateTime(r.poll_after)}</td>
                  <td><ExecutionLink id={r.n8n_execution_id} href={executionLink(workflows, r.stage, r.n8n_execution_id)} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Held leases">
      {leases.length === 0 ? <Empty>No video is leased.</Empty> : (
        <Table data-testid="leases">
            <thead><tr><th>Video</th><th>Channel</th><th>Status</th><th>Stage</th><th>Held by</th><th>Expires</th></tr></thead>
            <tbody>
              {leases.map((l) => (
                <tr key={l.video_id} data-video-id={l.video_id}>
                  <td><Link href={`/videos/${l.video_id}`}>{l.title ?? `Video ${l.video_id}`}</Link></td><td>{l.channel_slug}</td>
                  <td><StatusBadge value={l.status} /></td><td>{label(l.current_stage)}</td><td><code>{l.lease_owner}</code></td>
                  <td className="whitespace-nowrap">{formatDateTime(l.lease_expires_at)}{l.expired ? " (expired)" : ""}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Recent failures">
      {failures.length === 0 ? <Empty>No failed stages.</Empty> : (
        <Table data-testid="failures">
            <thead><tr><th>Finished</th><th>Video</th><th>Channel</th><th>Stage</th><th className="num">Attempt</th><th>Error</th><th>n8n execution</th></tr></thead>
            <tbody>
              {failures.map((f) => (
                <tr key={f.stage_run_id} data-stage-run-id={f.stage_run_id}>
                  <td className="whitespace-nowrap">{formatDateTime(f.finished_at)}</td>
                  <td><Link href={`/videos/${f.video_id}`}>{f.title ?? `Video ${f.video_id}`}</Link></td><td>{f.channel_slug}</td>
                  <td>{label(f.stage)}</td><td className="num">{f.attempt}</td>
                  <td><code>{f.error_code ?? "error"}</code> {f.error_message}{f.retryable === false ? " (not retryable)" : ""}</td>
                  <td><ExecutionLink id={f.n8n_execution_id} href={executionLink(workflows, f.stage, f.n8n_execution_id)} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>
    </Page>
  );
}
