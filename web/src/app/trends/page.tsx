import type { Metadata } from "next";
import Link from "next/link";

import { HBars, LineChart, StackedColumns } from "@/components/charts";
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
    <>
      <div className="page-head">
        <h1>Trends</h1>
        <nav className="range" aria-label="Range">
          {RANGES.map((d) => <Link key={d} href={link(d, by)} aria-current={d === days ? "true" : undefined}>Last {d} days</Link>)}
        </nav>
      </div>
      <p className="muted">{t.from} to {t.to}. Computed from the stored records on each visit.</p>
      <div className="cards" data-testid="trend-totals">
        <div className="card"><span className="value" data-testid="total-spend">{formatUsd(t.totals.spend)}</span><span className="caption">spent</span></div>
        <div className="card"><span className="value">{produced}</span><span className="caption">reached review</span></div>
        <div className="card"><span className="value">{failed}</span><span className="caption">failed</span></div>
        <div className="card"><span className="value">{percent(approved, approved + rejected)}</span><span className="caption">approval rate ({approved + rejected} decided)</span></div>
        <div className="card"><span className="value">{t.totals.published}</span><span className="caption">published</span></div>
      </div>
      <div className="actions">
        <span>Spend by</span>
        <nav className="range" aria-label="Spend grouping">
          <Link href={link(days, "provider")} aria-current={by === "provider" ? "true" : undefined}>Provider</Link>
          <Link href={link(days, "channel")} aria-current={by === "channel" ? "true" : undefined}>Channel</Link>
        </nav>
      </div>
      <StackedColumns title={`Spend per day by ${by} (USD)`} matrix={spend} money testId="chart-spend" />
      <div className="grid-2">
        <LineChart title="Videos per day" matrix={output} testId="chart-output" />
        <HBars title="Spend per channel (USD)" rows={t.channels.map((c) => ({ label: c.channel, value: c.spend }))} money testId="chart-channel-spend" />
      </div>
      <h2>Per channel</h2>
      <div className="table-wrap">
        <table data-testid="channel-trends">
          <thead><tr><th>Channel</th><th className="num">Spend</th><th className="num">Reached review</th><th className="num">Failed</th><th className="num">Approval rate</th></tr></thead>
          <tbody>{t.channels.map((c) => (
            <tr key={c.channel}><td>{c.channel}</td><td className="num">{formatUsd(c.spend)}</td><td className="num">{c.produced}</td>
              <td className="num">{c.failed}</td><td className="num">{percent(c.approved, c.approved + c.rejected)}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </>
  );
}
