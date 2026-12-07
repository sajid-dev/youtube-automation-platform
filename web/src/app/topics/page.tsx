import type { Metadata } from "next";

import { StatusBadge } from "@/components/status-badge";
import { Pager } from "@/components/pager";
import { enumParam, formatDateTime, intParam, label, pageParam, textParam } from "@/lib/format";
import { listTopics, TOPIC_PAGE_SIZE, TOPIC_STATUSES } from "@/server/queries/content";
import { channelOptions } from "@/server/queries/status";
import { FilterBar, FilterField } from "@/components/ui/filters";
import { Empty, Page, PageHeader } from "@/components/ui/page";
import { Input, NativeSelect } from "@/components/ui/input";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Topics" };
export const dynamic = "force-dynamic";

export default async function TopicsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const channelId = intParam(sp.channel);
  const status = enumParam(sp.status, TOPIC_STATUSES);
  const q = textParam(sp.q);
  const page = pageParam(sp.page);
  const [{ rows: topics, total }, channels] = await Promise.all([listTopics(channelId, status, q, page), channelOptions()]);
  return (
    <Page>
      <PageHeader title="Topics" description="Topic candidates per channel and pillar, with their selection score." />
      <FilterBar label="Filter topics" clearHref="/topics">
        <FilterField label="Search" className="min-w-44 max-w-72 flex-[1.5]"><Input type="search" name="q" defaultValue={q ?? ""} placeholder="Title" /></FilterField>
        <FilterField label="Channel">
          <NativeSelect name="channel" defaultValue={channelId ?? ""}>
            <option value="">All</option>
            {channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}
          </NativeSelect>
        </FilterField>
        <FilterField label="Status">
          <NativeSelect name="status" defaultValue={status ?? ""}>
            <option value="">All</option>
            {TOPIC_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
          </NativeSelect>
        </FilterField>
      </FilterBar>
      <div className="flex flex-col gap-3">
        {topics.length === 0 ? <Empty>No topics match.</Empty> : (
          <Table data-testid="topics">
            <thead><tr><th>Channel</th><th>Pillar</th><th>Title</th><th>Status</th><th className="num">Score</th><th>Rejection reason</th><th>Updated</th></tr></thead>
            <tbody>
              {topics.map((t) => (
                <tr key={t.id} data-topic-id={t.id}>
                  <td>{t.channel_slug}</td><td><code>{t.pillar_key}</code></td>
                  <td className="min-w-64"><span className="font-medium">{t.title}</span>{t.summary ? <p className="mt-0.5 text-muted-foreground">{t.summary}</p> : null}</td>
                  <td><StatusBadge value={t.status} /></td><td className="num">{t.selection_score ?? "—"}</td>
                  <td>{t.rejection_reason ?? ""}</td><td className="whitespace-nowrap">{formatDateTime(t.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        <Pager path="/topics" params={{ q, channel: channelId?.toString(), status }} page={page} pageSize={TOPIC_PAGE_SIZE} total={total} noun="topics" />
      </div>
    </Page>
  );
}
