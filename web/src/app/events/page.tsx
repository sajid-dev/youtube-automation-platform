import type { Metadata } from "next";
import Link from "next/link";

import { ActorName } from "@/components/actor-name";
import { PeriodField } from "@/components/filter-form";
import { Pager } from "@/components/pager";
import { StatusBadge } from "@/components/status-badge";
import { rangeLabel, RANGES } from "@/lib/charts";
import { periodChoice, periodQuery } from "@/lib/period";
import { resolvePeriod } from "@/server/queries/period";
import { enumParam, formatDateTime, intParam, label, pageParam, textParam } from "@/lib/format";
import { EVENT_LEVELS, eventActors, eventTypes, listEvents, PAGE_SIZE } from "@/server/queries/events";
import { channelOptions } from "@/server/queries/status";
import { FilterBar, FilterField } from "@/components/ui/filters";
import { Empty, Page, PageHeader } from "@/components/ui/page";
import { Input, NativeSelect } from "@/components/ui/input";
import { Alert } from "@/components/ui/alert";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Events" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function EventsPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const [types, actors] = await Promise.all([eventTypes(), eventActors()]);
  // Period: a preset (?days=), or From / To (?from=&to=, a date and time range, which wins); none for any time.
  const picked = periodChoice(sp, RANGES, 0);
  const choice = picked.choice.kind === "preset" && picked.choice.days === 0 ? undefined : picked.choice;
  const period = choice ? await resolvePeriod(choice) : undefined;
  const f = { type: enumParam(sp.type, types), level: enumParam(sp.level, EVENT_LEVELS), channelId: intParam(sp.channel),
    q: textParam(sp.q), start: period?.start, end: period?.end, actor: enumParam(sp.by, actors.map((a) => a.username)),
    page: pageParam(sp.page) };
  const custom = choice?.kind === "custom" ? choice : undefined;
  const [{ rows, total }, channels] = await Promise.all([listEvents(f), channelOptions()]);
  return (
    <Page>
      <PageHeader title="Events" description={<>Everything the pipeline did and every change made in the web application, with who made it, newest first.{period
        ? <> Showing {period.from.replace("T", " ")} to {period.to.replace("T", " ")} (production timezone).</> : null}
        </>} />
      {picked.error ? <Alert variant="warning"><p data-testid="range-error">{picked.error} Showing any time.</p></Alert> : null}
      <FilterBar label="Filter events" clearHref="/events">
        <FilterField label="Search" className="min-w-44 max-w-72 flex-[1.5]"><Input type="search" name="q" defaultValue={f.q ?? ""} placeholder="Message text" /></FilterField>
        <FilterField label="Type" className="max-w-64">
          <NativeSelect name="type" defaultValue={f.type ?? ""}><option value="">All</option>{types.map((t) => <option key={t} value={t}>{label(t)}</option>)}</NativeSelect>
        </FilterField>
        <FilterField label="Level" className="min-w-28 max-w-36">
          <NativeSelect name="level" defaultValue={f.level ?? ""}><option value="">All</option>{EVENT_LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}</NativeSelect>
        </FilterField>
        <FilterField label="By" className="max-w-56">
          <NativeSelect name="by" defaultValue={f.actor ?? ""}><option value="">Anyone</option>{actors.map((a) => (
            <option key={a.username} value={a.username}>{a.display_name === a.username ? a.username : `${a.display_name} (${a.username})`}</option>))}</NativeSelect>
        </FilterField>
        <FilterField label="Channel">
          <NativeSelect name="channel" defaultValue={f.channelId ?? ""}><option value="">All</option>{channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}</NativeSelect>
        </FilterField>
        <PeriodField presets={RANGES.map((d) => ({ value: String(d), label: d === 365 ? "Last year" : `Last ${rangeLabel(d)}` }))}
          initial={custom ? "custom" : choice?.kind === "preset" ? String(choice.days) : ""} from={custom?.from} to={custom?.to} />
      </FilterBar>
      <div className="flex flex-col gap-3">
        {rows.length === 0 ? <Empty>No events match.</Empty> : (
          <Table data-testid="event-log">
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Channel</th><th>Video</th><th>Stage</th><th>By</th><th>Message</th></tr></thead>
            <tbody>{rows.map((e) => (
              <tr key={e.id} data-event-id={e.id}>
                <td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td><td><code>{e.type}</code></td>
                <td>{e.channel_slug}</td><td>{e.video_id ? <Link href={`/videos/${e.video_id}`}>{e.video_id}</Link> : "—"}</td>
                <td>{label(e.stage)}</td><td><ActorName actor={e.actor} /></td><td>{e.message}</td>
              </tr>
            ))}</tbody>
          </Table>
        )}
        <Pager path="/events" params={{ q: f.q, type: f.type, level: f.level, by: f.actor, channel: f.channelId?.toString(), ...(choice ? periodQuery(choice) : {}) }}
          page={f.page} pageSize={PAGE_SIZE} total={total} noun="events" />
      </div>
    </Page>
  );
}
