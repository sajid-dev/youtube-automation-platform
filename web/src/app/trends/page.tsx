import type { Metadata } from "next";

import { HBars, LineChart, StackedColumns } from "@/components/charts";
import { Page, PageHeader, Section, Stat, Stats } from "@/components/ui/page";
import { Segmented } from "@/components/ui/segmented";
import { Table } from "@/components/ui/table";
import { percent, RANGES, toMatrix, type Range } from "@/lib/charts";
import { enumParam, formatUsd } from "@/lib/format";
import { trends } from "@/server/queries/trends";

export const metadata: Metadata = { title: "Trends" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function TrendsPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const days = (Number(enumParam(sp.days, ["7", "30", "90"] as const) ?? "30") as Range);
  const by = enumParam(sp.by, ["provider", "channel"] as const) ?? "provider";
  const t = await trends(days, by);
  const spend = toMatrix(t.spend, t.days);
  const output = toMatrix(t.output, t.days);
  const produced = t.channels.reduce((s, c) => s + c.produced, 0);
  const failed = t.channels.reduce((s, c) => s + c.failed, 0);
  const approved = t.channels.reduce((s, c) => s + c.approved, 0);
  const rejected = t.channels.reduce((s, c) => s + c.rejected, 0);
  const link = (d: number, b: string) => `/trends?days=${d}&by=${b}`;
  return (
    <Page>
      <PageHeader title="Trends" description={<>{t.from} to {t.to}. Computed from the stored records on each visit.</>}
        actions={<Segmented label="Range" items={RANGES.map((d) => ({ href: link(d, by), label: `Last ${d} days`, current: d === days }))} />} />
      <Stats className="xl:grid-cols-5" data-testid="trend-totals">
        <Stat label="Spent" value={formatUsd(t.totals.spend)} testId="total-spend" icon="money" tone="green" />
        <Stat label="Reached review" value={produced} icon="review" tone="violet" />
        <Stat label="Failed" value={failed} icon="alert" tone="orange" />
        <Stat label="Approval rate" value={percent(approved, approved + rejected)} detail={`${approved + rejected} decided`} icon="trends" tone="blue" />
        <Stat label="Published" value={t.totals.published} icon="upload" tone="green" />
      </Stats>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm text-muted-foreground">Spend by</span>
          <Segmented label="Spend grouping" items={[
            { href: link(days, "provider"), label: "Provider", current: by === "provider" },
            { href: link(days, "channel"), label: "Channel", current: by === "channel" },
          ]} />
        </div>
        <StackedColumns title={`Spend per day by ${by} (USD)`} matrix={spend} money testId="chart-spend" />
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <LineChart title="Videos per day" matrix={output} testId="chart-output" />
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
