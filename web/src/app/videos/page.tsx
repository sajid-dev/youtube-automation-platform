import type { Metadata } from "next";
import Link from "next/link";

import { StatusBadge } from "@/components/status-badge";
import { dateParam, enumParam, formatUsd, intParam, label } from "@/lib/format";
import { channelOptions, listVideos, VIDEO_FORMATS, VIDEO_STATUSES } from "@/server/queries/status";

export const metadata: Metadata = { title: "Videos" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function VideosPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const filters = {
    channelId: intParam(sp.channel),
    date: dateParam(sp.date),
    status: enumParam(sp.status, VIDEO_STATUSES),
    format: enumParam(sp.format, VIDEO_FORMATS),
  };
  const [videos, channels] = await Promise.all([listVideos(filters), channelOptions()]);

  return (
    <>
      <h1>Videos</h1>
      <form className="filters" method="get" role="search" aria-label="Filter videos">
        <label>Channel
          <select name="channel" defaultValue={filters.channelId ?? ""}>
            <option value="">All</option>
            {channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}
          </select>
        </label>
        <label>Production date<input type="date" name="date" defaultValue={filters.date ?? ""} /></label>
        <label>Status
          <select name="status" defaultValue={filters.status ?? ""}>
            <option value="">All</option>
            {VIDEO_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
          </select>
        </label>
        <label>Format
          <select name="format" defaultValue={filters.format ?? ""}>
            <option value="">All</option>
            {VIDEO_FORMATS.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
        </label>
        <button type="submit">Filter</button>
        <Link href="/videos">Clear</Link>
      </form>
      {videos.length === 0 ? <p className="muted">No videos match.</p> : (
        <div className="table-wrap">
          <table data-testid="video-list">
            <thead><tr><th>ID</th><th>Date</th><th>Slot</th><th>Channel</th><th>Format</th><th>Title</th><th>Status</th><th>Stage</th><th>Spent</th></tr></thead>
            <tbody>
              {videos.map((v) => (
                <tr key={v.id} data-video-id={v.id}>
                  <td>{v.id}</td><td className="nowrap">{v.production_date}</td><td>{v.slot_number}</td>
                  <td>{v.channel_slug}</td><td>{v.format}</td>
                  <td><Link href={`/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                  <td><StatusBadge value={v.status} /></td><td>{label(v.current_stage)}</td><td>{formatUsd(v.spent_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {videos.length === 200 ? <p className="muted">Showing the newest 200; narrow the filters to see others.</p> : null}
    </>
  );
}
