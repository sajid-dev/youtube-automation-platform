import type { Metadata } from "next";

import { AutoRefresh } from "@/components/auto-refresh";
import { isMoving } from "@/lib/progress";
import { Pager } from "@/components/pager";
import { VideoTable } from "@/components/video-table";
import { dateParam, enumParam, intParam, label, pageParam, textParam } from "@/lib/format";
import { channelOptions, listVideos, VIDEO_FORMATS, VIDEO_PAGE_SIZE, VIDEO_STATUSES } from "@/server/queries/status";
import { Check, Input, NativeSelect } from "@/components/ui/input";
import { FilterBar, FilterField } from "@/components/ui/filters";
import { Empty, Page, PageHeader } from "@/components/ui/page";
import { Segmented } from "@/components/ui/segmented";
import { withQuery } from "@/lib/period";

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
    q: textParam(sp.q),
    page: pageParam(sp.page),
    stopped: sp.stopped === "1",
  };
  const [{ rows: videos, total }, channels] = await Promise.all([listVideos(filters), channelOptions()]);
  // The filters in the URL, without the page: changing one returns to page 1.
  const params = { q: filters.q, channel: filters.channelId?.toString(), date: filters.date, status: filters.status,
    format: filters.format, stopped: filters.stopped ? "1" : undefined };

  return (
    <Page>
      <PageHeader title="Videos" description="Stopped videos (failed, quality failed, budget blocked) can be retried or abandoned together, up to 50 at a time. Approvals are always one video at a time."
        actions={videos.some((v) => isMoving(v.status)) ? <AutoRefresh /> : null} />
      <div className="max-w-full overflow-x-auto"><Segmented label="Status" items={[undefined, ...VIDEO_STATUSES].map((s) => (
        { href: withQuery("/videos", { ...params, status: s }), label: s ? label(s) : "All statuses", current: filters.status === s }
      ))} /></div>
      <FilterBar label="Filter videos" clearHref="/videos">
        {filters.status ? <input type="hidden" name="status" value={filters.status} /> : null}
        <FilterField label="Search" className="min-w-44 max-w-72 flex-[1.5]"><Input type="search" name="q" defaultValue={filters.q ?? ""} placeholder="Title or ID" /></FilterField>
        <FilterField label="Channel">
          <NativeSelect name="channel" defaultValue={filters.channelId ?? ""}>
            <option value="">All</option>
            {channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}
          </NativeSelect>
        </FilterField>
        <FilterField label="Production date"><Input type="date" name="date" defaultValue={filters.date ?? ""} /></FilterField>
        <FilterField label="Format" className="min-w-28 max-w-36">
          <NativeSelect name="format" defaultValue={filters.format ?? ""}>
            <option value="">All</option>
            {VIDEO_FORMATS.map((f) => <option key={f} value={f}>{f}</option>)}
          </NativeSelect>
        </FilterField>
        <label className="flex h-9 items-center gap-2 text-sm"><Check name="stopped" value="1" defaultChecked={filters.stopped} /> Stopped only</label>
      </FilterBar>
      <div className="flex flex-col gap-3">
        {videos.length === 0 ? <Empty>No videos match.</Empty> : (
          <VideoTable videos={videos.map((v) => ({ id: v.id, production_date: v.production_date, slot_number: v.slot_number,
            channel_slug: v.channel_slug, format: v.format, title: v.title, status: v.status, current_stage: v.current_stage,
            spent_usd: v.spent_usd }))} />
        )}
        <Pager path="/videos" params={params} page={filters.page} pageSize={VIDEO_PAGE_SIZE} total={total} noun="videos" />
      </div>
    </Page>
  );
}
