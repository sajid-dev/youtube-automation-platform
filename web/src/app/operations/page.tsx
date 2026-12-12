import type { Metadata } from "next";
import Link from "next/link";

import { ActorName } from "@/components/actor-name";
import { AutoRefresh } from "@/components/auto-refresh";
import { OperationsControls } from "@/components/operations-controls";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { formatDateTime } from "@/lib/format";
import { operations } from "@/server/queries/admin";

export const metadata: Metadata = { title: "Operations" };
export const dynamic = "force-dynamic";

export default async function OperationsPage() {
  const { state, actions, probes } = await operations();
  return (
    <Page>
      <PageHeader title="Operations" description="Service health, production controls and backups." actions={<AutoRefresh />} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        <Card role="region" aria-labelledby="health-h">
          <CardHeader><CardTitle id="health-h">Service health</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-5">
            <ul className="flex flex-col divide-y rounded-lg border" data-testid="health">
              {probes.map((p) => (
                <li key={p.name} data-service={p.name} data-ok={p.ok} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5">
                  <Badge tone={p.ok ? "ok" : "bad"} className="w-16 justify-center">{p.ok ? "OK" : "Problem"}</Badge>
                  <span className="font-medium">{p.name}</span><span className="text-muted-foreground">{p.detail}</span>
                </li>
              ))}
            </ul>
            {state ? (
              <dl className="grid grid-cols-[minmax(8rem,max-content)_1fr] gap-x-8 gap-y-3 [&_dt]:text-muted-foreground">
                <dt>Production</dt><dd data-testid="production-state">{state.scheduler_enabled ? "running" : "paused"}{state.disk_space_low ? ", stopped: disk nearly full" : ""}</dd>
                <dt>Newest backup</dt><dd>{formatDateTime(state.last_backup_at)}</dd>
                <dt>Backup requested</dt><dd>{state.backup_requested_at ? formatDateTime(state.backup_requested_at) : "—"}</dd>
                <dt>Leases</dt><dd>{state.held_leases} held, {state.expired_leases} expired</dd>
                <dt>Needs you</dt><dd><Link href="/review">{state.awaiting_review} to review</Link>, <Link href="/videos?stopped=1">{state.stopped_videos} stopped</Link></dd>
              </dl>
            ) : null}
          </CardContent>
        </Card>
        <Card role="region" aria-labelledby="controls-h">
          <CardHeader><CardTitle id="controls-h">Controls</CardTitle></CardHeader>
          <CardContent>
            <OperationsControls paused={state ? !state.scheduler_enabled : false} />
          </CardContent>
        </Card>
      </div>
      <Section title="Recent operator actions" actions={<Link href="/events?type=operator_action">All operator actions</Link>}>
        {actions.length === 0 ? <Empty>None yet.</Empty> : (
          <Table data-testid="operator-actions">
            <thead><tr><th>Time</th><th>Action</th><th>By</th><th>Message</th></tr></thead>
            <tbody>{actions.map((a) => (
              <tr key={a.id}><td className="whitespace-nowrap">{formatDateTime(a.occurred_at)}</td><td>{a.action ? <code>{a.action}</code> : "—"}</td><td><ActorName actor={a.actor} /></td><td>{a.message}</td></tr>
            ))}</tbody>
          </Table>
        )}
      </Section>
    </Page>
  );
}
