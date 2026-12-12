import type { Metadata } from "next";
import Link from "next/link";

import { AutoRefresh } from "@/components/auto-refresh";
import { Pager } from "@/components/pager";
import { CreateStories } from "@/components/story-forms";
import { Badge } from "@/components/ui/badge";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { Segmented } from "@/components/ui/segmented";
import { Table } from "@/components/ui/table";
import { enumParam, formatDateTime, formatUsd, intParam, label, pageParam } from "@/lib/format";
import { withQuery } from "@/lib/period";
import { stageName } from "@/lib/progress";
import { STORY_STATE_LABEL, STORY_STATE_SHORT, storyState, type StoryState } from "@/lib/story";
import { listStories, STORY_PAGE_SIZE, storyChannels, type StoryRow } from "@/server/queries/stories";

export const metadata: Metadata = { title: "Stories" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;
const TONE = { waiting_approval: "attention", writing: "busy", stopped: "bad", approved: "ok", rejected: "neutral" } as const;
const ORDER: StoryState[] = ["waiting_approval", "writing", "stopped", "approved", "rejected"];

/** Where a story is, in a word or two. */
function where(s: StoryRow, state: StoryState): string {
  if (state === "writing") return s.current_stage ? stageName(s.current_stage) : "Starting";
  if (state === "stopped") {
    // "script_write: no attempts left (3)" reads as "Script: no attempts left (3)".
    const [stage, ...why] = (s.failure_reason ?? s.skip_reason ?? label(s.status)).split(": ");
    return why.length ? `${stageName(stage!)}: ${why.join(": ")}` : stage!;
  }
  if (state === "rejected") return s.skip_reason?.replace("Story rejected: ", "") ?? "Abandoned";
  if (state === "approved") return `Video: ${label(s.status)}`;
  return "Ready to read";
}

export default async function StoriesPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const channelId = intParam(sp.channel);
  const wanted = enumParam(sp.state, ORDER);
  const page = pageParam(sp.page);
  const [channels, { rows: stories, total, writing }] = await Promise.all([storyChannels(), listStories({ channelId, state: wanted, page })]);
  const link = (channel: number | undefined, state: StoryState | undefined) => withQuery("/stories", { channel: channel?.toString(), state });
  const chosen = channels.filter((c) => channelId === undefined || c.id === channelId);
  // Over several pages, a channel with no row on this one is left out.
  const shown = total > STORY_PAGE_SIZE ? chosen.filter((c) => stories.some((s) => s.channel_id === c.id)) : chosen;

  return (
    <Page>
      <PageHeader title="Stories" actions={writing ? <AutoRefresh seconds={10} /> : null}
        description="A story is the topic, research, script, script check and storyboard. Images, voice and video are made only after you approve it." />
      <CreateStories channels={channels} selected={channelId} />
      <div className="flex flex-wrap items-center gap-3">
      {channels.length > 1 ? (
        <div className="max-w-full overflow-x-auto"><Segmented label="Channel" items={[
          { href: link(undefined, wanted), label: "All channels", current: channelId === undefined },
          ...channels.map((c) => ({ href: link(c.id, wanted), label: c.display_name, current: c.id === channelId })),
        ]} /></div>
      ) : null}
      <div className="max-w-full overflow-x-auto"><Segmented label="State of the story" items={[
        { href: link(channelId, undefined), label: "All states", current: wanted === undefined },
        ...ORDER.map((s) => ({ href: link(channelId, s), label: STORY_STATE_SHORT[s], current: s === wanted })),
      ]} /></div>
      </div>
      {chosen.length === 0 ? <Empty>No channel is registered yet.</Empty> : shown.map((c) => {
        const rows = stories.filter((s) => s.channel_id === c.id);
        return (
          <Section key={c.id} title={c.display_name} data-channel={c.slug}>
            {rows.length === 0 ? <Empty>{wanted ? `No story is "${STORY_STATE_LABEL[wanted]}".` : "No stories yet. Create some above."}</Empty> : (
              <Table data-testid="stories" className="min-w-[44rem] table-fixed">
                <thead><tr><th className="w-[32%]">Story</th><th className="w-[9%]">Format</th><th className="w-[13%]">State</th><th className="w-[18%]">Where it is</th><th className="num w-[9%]">Spent</th><th className="w-[19%]">Updated</th></tr></thead>
                <tbody>
                  {rows.map((s) => {
                    const state = storyState(s);
                    return (
                      <tr key={s.id} data-video-id={s.id} data-state={state}>
                        <td className="font-medium"><Link href={`/stories/${s.id}`}>{s.title ?? `Story ${s.id}`}</Link></td>
                        <td>{s.format}</td>
                        <td><Badge tone={TONE[state]}>{STORY_STATE_SHORT[state]}</Badge></td>
                        <td className="text-sm text-muted-foreground"><span className="line-clamp-2 break-words" title={where(s, state)}>{where(s, state)}</span></td>
                        <td className="num">{formatUsd(s.spent_usd)}</td>
                        <td>{formatDateTime(s.updated_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </Table>
            )}
          </Section>
        );
      })}
      <Pager path="/stories" params={{ channel: channelId?.toString(), state: wanted }} page={page} pageSize={STORY_PAGE_SIZE} total={total} noun="stories" />
    </Page>
  );
}
