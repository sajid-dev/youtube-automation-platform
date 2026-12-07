import Link from "next/link";

import { AutoRefresh } from "@/components/auto-refresh";
import { BudgetMeter, Panel, PanelEmpty, PanelList, StatusBar } from "@/components/overview";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertTitle } from "@/components/ui/alert";
import { Empty, Figures, Page, PageHeader, Section, Stat, Stats } from "@/components/ui/page";
import { RangePicker } from "@/components/range-picker";
import { Table } from "@/components/ui/table";
import { percent, RANGES } from "@/lib/charts";
import { periodChoice, periodQuery, withQuery } from "@/lib/period";
import { formatBudget, formatDateTime, formatUsd, label, periodNow } from "@/lib/format";
import { overview, TimezoneMissing } from "@/server/queries/overview";
import { resolvePeriod } from "@/server/queries/period";
import { periodSummary } from "@/server/queries/trends";

export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

// The period totals' range: today, the last 7 days up to three years (?days=), or a date and time range (?from=&to=).
const PERIODS = [1, ...RANGES] as const;

export default async function OverviewPage({ searchParams }: { searchParams: Search }) {
  const { choice, error } = periodChoice(await searchParams, PERIODS, 30);
  let data: Awaited<ReturnType<typeof overview>>;
  try {
    data = await overview();
  } catch (err) {
    if (err instanceof TimezoneMissing) {
      return (
        <Page>
          <PageHeader title="Overview" />
          <Alert variant="warning">
            <AlertTitle>The production timezone is not set yet, so there is no production day.</AlertTitle>
            <p>Set the <code>timezone</code> setting (installation runbook) and reload.</p>
          </Alert>
        </Page>
      );
    }
    throw err;
  }
  const { day, summary, budget, channels, counts, events, publications } = data;
  const range = await resolvePeriod(choice);
  const period = await periodSummary(range);
  const sum = (k: "produced" | "failed" | "approved" | "rejected") => period.channels.reduce((s, c) => s + c[k], 0);
  const decided = sum("approved") + sum("rejected");
  const budgets = new Map(channels.map((c) => [c.id, c]));

  const active = channels.filter((c) => c.status === "active").length;
  const todayTotal = summary.byStatus.reduce((s, x) => s + x.count, 0);

  return (
    <Page>
      <PageHeader title="Overview" description={<>Production day {day}</>}
        actions={<AutoRefresh />} />
      {!data.paused ? null : (
        <Alert variant="warning" data-testid="paused-notice">
          <p>Scheduled production is paused. <Link href="/operations">Resume it on the Operations page.</Link></p>
        </Alert>
      )}
      <Stats>
        <Stat href="/videos?status=ready_for_review" label="Awaiting review" value={counts.awaiting_review} testId="awaiting-review" icon="review" tone="purple"
          detail="Videos waiting for your decision" />
        <Stat href="/monitor" label="Need attention" value={counts.needs_attention} testId="needs-attention" icon="alert" tone="amber"
          detail="Failed, quality failed or budget blocked" />
        <Stat href="/review" label="Decisions pending" value={counts.pending_niches + counts.pending_links} icon="niches" tone="blue"
          detail={`${counts.pending_niches} niches · ${counts.pending_links} channel links`} />
        <Stat href="/channels" label="Active channels" value={active} testId="active-channels" icon="channels" tone="teal"
          detail={channels.length > active ? `${channels.length - active} paused or signed out`
            : active > 0 ? "All producing on schedule" : "None producing yet"} />
      </Stats>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Panel className="lg:col-span-2" title="Today's production" data-testid="plan"
          description={summary.plan
            ? <span className="inline-flex flex-wrap items-center gap-2">Plan <StatusBadge value={summary.plan.status} />
                {summary.plan.total_slots} slots · {todayTotal} {todayTotal === 1 ? "video" : "videos"}</span>
            : "No plan for today yet."}
          actions={<Link href={`/videos?date=${day}`}>All of today&apos;s videos</Link>}>
          {todayTotal > 0 ? <div className="border-b px-5 py-4"><StatusBar items={summary.byStatus} /></div> : null}
          {summary.videos.length === 0 ? <PanelEmpty>No videos for today yet.</PanelEmpty> : (
            <PanelList data-testid="today-videos">
              {summary.videos.slice(0, 8).map((v) => (
                <li key={v.id} className="flex items-center gap-4 px-5 py-3 text-sm">
                  <span className="w-6 shrink-0 text-right text-muted-foreground tabular-nums">{v.slot_number}</span>
                  <div className="flex min-w-0 flex-1 flex-col">
                    <Link href={`/videos/${v.id}`} className="truncate font-medium">{v.title ?? `Video ${v.id}`}</Link>
                    <span className="truncate text-xs text-muted-foreground">{v.channel_name} · {v.format}{v.current_stage ? ` · ${label(v.current_stage)}` : ""}</span>
                  </div>
                  <span className="hidden text-muted-foreground tabular-nums sm:inline">{formatUsd(v.spent_usd)}</span>
                  <StatusBadge value={v.status} />
                </li>
              ))}
            </PanelList>
          )}
          {summary.videos.length > 8 ? (
            <p className="border-t px-5 py-3 text-sm text-muted-foreground">
              {summary.videos.length - 8} more · <Link href={`/videos?date=${day}`}>see all</Link></p>
          ) : null}
        </Panel>

        <Panel title="Daily budget" description="Every channel together, today" data-testid="day-budget"
          actions={<Link href="/usage?days=1">Model usage</Link>}>
          <div className="flex flex-col gap-5 px-5 py-5">
            <div className="flex items-baseline gap-2">
              <span className="text-3xl font-semibold tabular-nums tracking-tight" data-testid="day-spent">{formatUsd(budget.day_spent_usd)}</span>
              <span className="text-sm text-muted-foreground">spent of {formatUsd(budget.daily_cap_usd)}</span>
            </div>
            <BudgetMeter cap={budget.daily_cap_usd} spent={budget.day_spent_usd} reserved={budget.day_reserved_usd} />
            <dl className="grid grid-cols-3 gap-3 text-sm">
              <div><dt className="text-xs text-muted-foreground">Reserved</dt><dd className="font-medium tabular-nums">{formatUsd(budget.day_reserved_usd)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Left</dt><dd className="font-medium tabular-nums" data-testid="day-remaining">{formatUsd(budget.day_remaining_usd)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Cap</dt><dd className="font-medium tabular-nums">{formatUsd(budget.daily_cap_usd)}</dd></div>
            </dl>
          </div>
        </Panel>
      </div>

      <Section title={`Totals for ${range.label}`} data-testid="period-totals"
        description={<>{range.from.replace("T", " ")} to {range.to.replace("T", " ")} (production timezone). Per channel: spend,
          output and decisions in this period, and the channel&apos;s own budget with what is left of it now. Charts over time:{" "}
          <Link href={withQuery("/trends", choice.kind === "preset" && choice.days === 1 ? { from: range.from, to: range.to } : periodQuery(choice))}>Trends</Link>.</>}>
        <RangePicker path="/" presets={PERIODS} period={range} error={error ? `${error} Showing the last 30 days.` : undefined} />
        <Figures items={[
          { label: "Spent", value: formatUsd(period.totals.spend), testId: "period-spend" },
          { label: "Reached review", value: sum("produced"), testId: "period-produced" },
          { label: "Failed", value: sum("failed") },
          { label: "Approval rate", value: percent(sum("approved"), decided), detail: `${decided} decided` },
          { label: "Published", value: period.totals.published, testId: "period-published" },
        ]} />
        {period.channels.length === 0 ? <Empty>No channels yet.</Empty> : (
          <Table data-testid="period-channels">
            <thead><tr>
              <th>Channel</th><th>Status</th><th className="num">Spend</th><th className="num">Reached review</th><th className="num">Failed</th>
              <th className="num">Approval rate</th><th className="num">Channel budget</th><th className="num">Left in budget</th>
            </tr></thead>
            <tbody>{period.channels.map((c) => {
              // The channel's own budget (FR-1406): its amount per day, month or year and what is left of it now,
              // whatever period the table shows.
              const b = budgets.get(c.id);
              return (
                <tr key={c.id} data-channel={c.slug}>
                  <td className="font-medium"><Link href={`/channels/${c.id}`}>{c.channel}</Link></td><td><StatusBadge value={c.status} /></td>
                  <td className="num">{formatUsd(c.spend)}</td><td className="num">{c.produced}</td><td className="num">{c.failed}</td>
                  <td className="num">{percent(c.approved, c.approved + c.rejected)}</td>
                  <td className="num">{b ? formatBudget(b.channel_allocation_usd, b.channel_budget_period) : "—"}</td>
                  <td className="num" data-remaining={b?.channel_remaining_usd ?? undefined}>
                    {!b || b.channel_allocation_usd === null ? "—" : `${formatUsd(b.channel_remaining_usd)} ${periodNow(b.channel_budget_period)}`}
                  </td>
                </tr>
              );
            })}</tbody>
          </Table>
        )}
      </Section>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel title="Recent publications" actions={<Link href="/videos?status=published">Published videos</Link>}>
          {publications.length === 0 ? <PanelEmpty>Nothing has been uploaded yet.</PanelEmpty> : (
            <PanelList data-testid="publications">
              {publications.map((p) => (
                <li key={p.video_id} data-video-id={p.video_id} className="flex items-center gap-4 px-5 py-3 text-sm">
                  <div className="flex min-w-0 flex-1 flex-col">
                    <Link href={`/videos/${p.video_id}`} className="truncate font-medium">{p.title ?? `Video ${p.video_id}`}</Link>
                    <span className="truncate text-xs text-muted-foreground">
                      {p.channel_slug} · {p.published_at ? `published ${formatDateTime(p.published_at)}` : p.publish_at ? `scheduled for ${formatDateTime(p.publish_at)}` : "not scheduled"}
                    </span>
                  </div>
                  {p.youtube_url ? <a href={p.youtube_url} target="_blank" rel="noreferrer noopener" className="shrink-0">YouTube ↗</a> : null}
                  <StatusBadge value={p.status} />
                </li>
              ))}
            </PanelList>
          )}
        </Panel>

        <Panel title="Recent events" actions={<Link href="/events">All events</Link>}>
          {events.length === 0 ? <PanelEmpty>No events yet.</PanelEmpty> : (
            <PanelList data-testid="recent-events">
              {events.map((e) => (
                <li key={e.id} className="flex items-start gap-3 px-5 py-3 text-sm">
                  <span className="w-16 shrink-0 pt-0.5"><StatusBadge value={e.level} /></span>
                  <div className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate"><code className="text-xs">{e.type}</code>{e.message ? <span className="text-muted-foreground"> · {e.message}</span> : null}</span>
                    <span className="truncate text-xs text-muted-foreground">
                      {formatDateTime(e.occurred_at)}{e.channel_slug ? ` · ${e.channel_slug}` : ""}
                      {e.video_id ? <> · <Link href={`/videos/${e.video_id}`}>video {e.video_id}</Link></> : null}
                    </span>
                  </div>
                </li>
              ))}
            </PanelList>
          )}
        </Panel>
      </div>
    </Page>
  );
}
