import type { Metadata } from "next";

import { HBars, LineChart, StackedColumns } from "@/components/charts";
import { Page, PageHeader, Section, Stat, Stats } from "@/components/ui/page";
import { RangePicker } from "@/components/range-picker";
import { Segmented } from "@/components/ui/segmented";
import { Table } from "@/components/ui/table";
import { percent, RANGES, toMatrix } from "@/lib/charts";
import { periodChoice, periodQuery, withQuery } from "@/lib/period";
import { enumParam, formatUsd } from "@/lib/format";
import { resolvePeriod } from "@/server/queries/period";
import { trends } from "@/server/queries/trends";

export const metadata: Metadata = { title: "Trends" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function TrendsPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const { choice, error } = periodChoice(sp, RANGES, 30);
  const period = await resolvePeriod(choice);
  const by = enumParam(sp.by, ["provider", "channel"] as const) ?? "provider";
  const t = await trends(period, by);
  const grain = period.grain;
  const spend = toMatrix(t.spend, t.days, grain);
  const output = toMatrix(t.output, t.days, grain);
  const produced = t.channels.reduce((s, c) => s + c.produced, 0);
  const failed = t.channels.reduce((s, c) => s + c.failed, 0);
  const approved = t.channels.reduce((s, c) => s + c.approved, 0);
  const rejected = t.channels.reduce((s, c) => s + c.rejected, 0);
  const link = (b: string) => withQuery("/trends", { ...periodQuery(choice), by: b });
  return (
    <Page>
      <PageHeader title="Trends" description={<>{period.from.replace("T", " ")} to {period.to.replace("T", " ")} (production timezone).
          Computed from the stored records on each visit.{grain === "day" || grain === "hour" ? null
          : ` Charts add up ${grain}s; the first ${grain} counts from ${period.from.slice(0, 10)}.`}</>}
 />
      <RangePicker path="/trends" presets={RANGES} period={period} keep={{ by }} error={error ? `${error} Showing the last 30 days.` : undefined} />
      <Stats className="xl:grid-cols-5" data-testid="trend-totals">
        <Stat label="Spent" value={formatUsd(t.totals.spend)} testId="total-spend" icon="money" tone="green" />
        <Stat label="Reached review" value={produced} icon="review" tone="purple" />
        <Stat label="Failed" value={failed} icon="alert" tone="amber" />
        <Stat label="Approval rate" value={percent(approved, approved + rejected)} detail={`${approved + rejected} decided`} icon="trends" tone="blue" />
        <Stat label="Published" value={t.totals.published} icon="upload" tone="green" />
      </Stats>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm text-muted-foreground">Spend by</span>
          <Segmented label="Spend grouping" items={[
            { href: link("provider"), label: "Provider", current: by === "provider" },
            { href: link("channel"), label: "Channel", current: by === "channel" },
          ]} />
        </div>
        <StackedColumns title={`Spend per ${grain} by ${by} (USD)`} matrix={spend} money testId="chart-spend" />
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <LineChart title={`Videos per ${grain}`} matrix={output} testId="chart-output" />
          <HBars title="Spend per channel (USD)" rows={t.channels.map((c) => ({ label: c.channel, value: c.spend }))} money testId="chart-channel-spend" />
        </div>
      </div>
      <Section title="Per channel">
        <Table data-testid="channel-trends">
          <thead><tr><th>Channel</th><th className="num">Spend</th><th className="num">Reached review</th><th className="num">Failed</th><th className="num">Approval rate</th></tr></thead>
          <tbody>{t.channels.map((c) => (
            <tr key={c.channel}><td className="font-medium">{c.channel}</td><td className="num">{formatUsd(c.spend)}</td><td className="num">{c.produced}</td>
              <td className="num">{c.failed}</td><td className="num">{percent(c.approved, c.approved + c.rejected)}</td></tr>
          ))}</tbody>
        </Table>
      </Section>
    </Page>
  );
}
