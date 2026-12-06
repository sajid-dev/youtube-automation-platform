import type { Metadata } from "next";
import Link from "next/link";

import { AutoRefresh } from "@/components/auto-refresh";
import { OperationsControls } from "@/components/operations-controls";
import { formatDateTime } from "@/lib/format";
import { operations } from "@/server/queries/admin";

export const metadata: Metadata = { title: "Operations" };
export const dynamic = "force-dynamic";

export default async function OperationsPage() {
  const { state, actions, probes } = await operations();
  return (
    <>
      <div className="page-head"><h1>Operations</h1><AutoRefresh /></div>
      <div className="grid-2">
        <section className="panel" aria-labelledby="health-h">
          <h2 id="health-h">Service health</h2>
          <ul className="health" data-testid="health">
            {probes.map((p) => (
              <li key={p.name} data-service={p.name} data-ok={p.ok}>
                <span className={`badge ${p.ok ? "badge-ok" : "badge-bad"}`}>{p.ok ? "OK" : "Problem"}</span>
                <span className="state">{p.name}</span><span className="muted">{p.detail}</span>
              </li>
            ))}
          </ul>
          {state ? (
            <dl className="facts">
              <dt>Production</dt><dd data-testid="production-state">{state.scheduler_enabled ? "running" : "paused"}{state.disk_space_low ? ", stopped: disk nearly full" : ""}</dd>
              <dt>Newest backup</dt><dd>{formatDateTime(state.last_backup_at)}</dd>
              <dt>Backup requested</dt><dd>{state.backup_requested_at ? formatDateTime(state.backup_requested_at) : "—"}</dd>
              <dt>Leases</dt><dd>{state.held_leases} held, {state.expired_leases} expired</dd>
              <dt>Needs you</dt><dd><Link href="/review">{state.awaiting_review} to review</Link>, <Link href="/videos?stopped=1">{state.stopped_videos} stopped</Link></dd>
            </dl>
          ) : null}
        </section>
        <section className="panel" aria-labelledby="controls-h">
          <h2 id="controls-h">Controls</h2>
          <OperationsControls paused={state ? !state.scheduler_enabled : false} />
        </section>
      </div>
      <h2>Recent operator actions</h2>
      {actions.length === 0 ? <p className="muted">None yet.</p> : (
        <div className="table-wrap">
          <table data-testid="operator-actions">
            <thead><tr><th>Time</th><th>Action</th><th>Message</th></tr></thead>
            <tbody>{actions.map((a) => (
              <tr key={a.id}><td className="nowrap">{formatDateTime(a.occurred_at)}</td><td>{a.action ?? "—"}</td><td>{a.message}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <p><Link href="/events?type=operator_action">All operator actions</Link></p>
    </>
  );
}
