import type { Metadata } from "next";
import Link from "next/link";

import { StatusBadge } from "@/components/status-badge";
import { Pager } from "@/components/pager";
import { enumParam, formatDateTime, intParam, label, pageParam, textParam } from "@/lib/format";
import { listTopics, TOPIC_STATUSES } from "@/server/queries/content";
import { channelOptions } from "@/server/queries/status";

export const metadata: Metadata = { title: "Topics" };
export const dynamic = "force-dynamic";

export default async function TopicsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const channelId = intParam(sp.channel);
  const status = enumParam(sp.status, TOPIC_STATUSES);
  const q = textParam(sp.q);
  const page = pageParam(sp.page);
  const [rows, channels] = await Promise.all([listTopics(channelId, status, 51, q, page), channelOptions()]);
  const topics = rows.slice(0, 50);
  return (
    <>
      <h1>Topics</h1>
      <form className="filters" method="get" role="search" aria-label="Filter topics">
        <label>Search<input type="search" name="q" defaultValue={q ?? ""} placeholder="Title" /></label>
        <label>Channel
          <select name="channel" defaultValue={channelId ?? ""}>
            <option value="">All</option>
            {channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}
          </select>
        </label>
        <label>Status
          <select name="status" defaultValue={status ?? ""}>
            <option value="">All</option>
            {TOPIC_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
          </select>
        </label>
        <button type="submit">Filter</button>
        <Link href="/topics">Clear</Link>
      </form>
      {topics.length === 0 ? <p className="muted">No topics match.</p> : (
        <div className="table-wrap">
          <table data-testid="topics">
            <thead><tr><th>Channel</th><th>Pillar</th><th>Title</th><th>Status</th><th>Score</th><th>Rejection reason</th><th>Updated</th></tr></thead>
            <tbody>
              {topics.map((t) => (
                <tr key={t.id} data-topic-id={t.id}>
                  <td>{t.channel_slug}</td><td>{t.pillar_key}</td>
                  <td>{t.title}{t.summary ? <div className="muted">{t.summary}</div> : null}</td>
                  <td><StatusBadge value={t.status} /></td><td>{t.selection_score ?? "—"}</td>
                  <td>{t.rejection_reason ?? ""}</td><td className="nowrap">{formatDateTime(t.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager path="/topics" params={{ q, channel: channelId?.toString(), status }} page={page} more={rows.length > 50} />
    </>
  );
}
