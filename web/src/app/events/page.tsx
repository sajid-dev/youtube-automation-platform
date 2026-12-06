import type { Metadata } from "next";
import Link from "next/link";

import { Pager } from "@/components/pager";
import { StatusBadge } from "@/components/status-badge";
import { enumParam, formatDateTime, intParam, label, pageParam, textParam } from "@/lib/format";
import { EVENT_LEVELS, eventTypes, listEvents } from "@/server/queries/events";
import { channelOptions } from "@/server/queries/status";
import { FilterBar, FilterField } from "@/components/ui/filters";
import { Empty, Page, PageHeader } from "@/components/ui/page";
import { Input, NativeSelect } from "@/components/ui/input";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Events" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function EventsPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const types = await eventTypes();
  const f = { type: enumParam(sp.type, types), level: enumParam(sp.level, EVENT_LEVELS), channelId: intParam(sp.channel),
    q: textParam(sp.q), page: pageParam(sp.page) };
  const [{ rows, more }, channels] = await Promise.all([listEvents(f), channelOptions()]);
  return (
    <Page>
      <PageHeader title="Events" description="Everything the pipeline and the operator did, newest first." />
      <FilterBar label="Filter events" clearHref="/events">
        <FilterField label="Search" className="min-w-44 max-w-72 flex-[1.5]"><Input type="search" name="q" defaultValue={f.q ?? ""} placeholder="Message text" /></FilterField>
        <FilterField label="Type" className="max-w-64">
          <NativeSelect name="type" defaultValue={f.type ?? ""}><option value="">All</option>{types.map((t) => <option key={t} value={t}>{label(t)}</option>)}</NativeSelect>
        </FilterField>
        <FilterField label="Level" className="min-w-28 max-w-36">
          <NativeSelect name="level" defaultValue={f.level ?? ""}><option value="">All</option>{EVENT_LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}</NativeSelect>
        </FilterField>
        <FilterField label="Channel">
          <NativeSelect name="channel" defaultValue={f.channelId ?? ""}><option value="">All</option>{channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}</NativeSelect>
        </FilterField>
      </FilterBar>
      <div className="flex flex-col gap-3">
        {rows.length === 0 ? <Empty>No events match.</Empty> : (
          <Table data-testid="event-log">
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Channel</th><th>Video</th><th>Stage</th><th>Message</th></tr></thead>
            <tbody>{rows.map((e) => (
              <tr key={e.id} data-event-id={e.id}>
                <td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td><td><code>{e.type}</code></td>
                <td>{e.channel_slug}</td><td>{e.video_id ? <Link href={`/videos/${e.video_id}`}>{e.video_id}</Link> : "—"}</td>
                <td>{label(e.stage)}</td><td>{e.message}</td>
              </tr>
            ))}</tbody>
          </Table>
        )}
        <Pager path="/events" params={{ q: f.q, type: f.type, level: f.level, channel: f.channelId?.toString() }} page={f.page} more={more} />
      </div>
    </Page>
  );
}
