import type { Metadata } from "next";
import Link from "next/link";

import { Pager } from "@/components/pager";
import { StatusBadge } from "@/components/status-badge";
import { enumParam, formatDateTime, intParam, label, pageParam, textParam } from "@/lib/format";
import { EVENT_LEVELS, eventTypes, listEvents } from "@/server/queries/events";
import { channelOptions } from "@/server/queries/status";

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
    <>
      <h1>Events</h1>
      <form className="filters" method="get" role="search" aria-label="Filter events">
        <label>Search<input type="search" name="q" defaultValue={f.q ?? ""} placeholder="Message text" /></label>
        <label>Type
          <select name="type" defaultValue={f.type ?? ""}><option value="">All</option>{types.map((t) => <option key={t} value={t}>{label(t)}</option>)}</select>
        </label>
        <label>Level
          <select name="level" defaultValue={f.level ?? ""}><option value="">All</option>{EVENT_LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}</select>
        </label>
        <label>Channel
          <select name="channel" defaultValue={f.channelId ?? ""}><option value="">All</option>{channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}</select>
        </label>
        <button type="submit">Filter</button>
        <Link href="/events">Clear</Link>
      </form>
      {rows.length === 0 ? <p className="muted">No events match.</p> : (
        <div className="table-wrap">
          <table data-testid="event-log">
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Channel</th><th>Video</th><th>Stage</th><th>Message</th></tr></thead>
            <tbody>{rows.map((e) => (
              <tr key={e.id} data-event-id={e.id}>
                <td className="nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td><td>{e.type}</td>
                <td>{e.channel_slug}</td><td>{e.video_id ? <Link href={`/videos/${e.video_id}`}>{e.video_id}</Link> : "—"}</td>
                <td>{label(e.stage)}</td><td>{e.message}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <Pager path="/events" params={{ q: f.q, type: f.type, level: f.level, channel: f.channelId?.toString() }} page={f.page} more={more} />
    </>
  );
}
