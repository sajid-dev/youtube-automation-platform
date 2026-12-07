import type { Metadata } from "next";
import Link from "next/link";

import { Pager } from "@/components/pager";
import { RangePicker } from "@/components/range-picker";
import { Empty, Page, PageHeader, Section, Stat, Stats } from "@/components/ui/page";
import { Segmented } from "@/components/ui/segmented";
import { Table } from "@/components/ui/table";
import { ModelTable } from "@/components/usage-tables";
import { enumParam, formatDateTime, formatUsd, pageParam } from "@/lib/format";
import { periodChoice, periodQuery, withQuery } from "@/lib/period";
import { formatCount, otherUnits, RUN_KINDS, runKindLabel, runTitle, USAGE_RANGES } from "@/lib/usage";
import { resolvePeriod } from "@/server/queries/period";
import { USAGE_RUN_PAGE_SIZE, usagePage } from "@/server/queries/usage";

export const metadata: Metadata = { title: "Model usage" };
export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

// FR-1412: every run that used a model, with the tokens and other units of its calls and what they cost.
export default async function UsagePage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const { choice, error } = periodChoice(sp, USAGE_RANGES, 7);
  const period = await resolvePeriod(choice);
  const page = pageParam(sp.page);
  const kind = enumParam(sp.kind, RUN_KINDS);
  const u = await usagePage(period, kind, page);
  const link = (k: string | undefined) => withQuery("/usage", { ...periodQuery(choice), kind: k });
  return (
    <Page>
      <PageHeader title="Model usage"
        description={<>Every paid model call from {period.from.replace("T", " ")} to {period.to.replace("T", " ")} (production timezone), grouped by run: tokens in and out, other
          units, and cost. A run is a niche discovery, a channel-name request, or one video&apos;s production.</>}
 />
      <RangePicker path="/usage" presets={USAGE_RANGES} period={period} keep={{ kind }} error={error ? `${error} Showing the last 7 days.` : undefined} />

      <Stats className="xl:grid-cols-5" data-testid="usage-totals">
        <Stat label="Model calls" value={formatCount(u.totals.calls)} icon="usage" tone="blue" testId="usage-calls" />
        <Stat label="Input tokens" value={formatCount(u.totals.input_tokens)} icon="upload" tone="purple" testId="usage-input-tokens" />
        <Stat label="Output tokens" value={formatCount(u.totals.output_tokens)} icon="events" tone="teal" testId="usage-output-tokens" />
        <Stat label="Other units" value={<span className="text-base">{otherUnits(u.totals)}</span>} icon="topics" tone="amber" />
        <Stat label="Cost" value={formatUsd(u.totals.charged_usd)} icon="money" tone="green" testId="usage-cost"
          detail={u.totals.estimated ? `${u.totals.estimated} running, at estimate` : undefined} />
      </Stats>

      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-muted-foreground">Runs</span>
        <Segmented label="Kind of run" items={[
          { href: link(undefined), label: "All", current: kind === undefined },
          ...RUN_KINDS.map((k) => ({ href: link(k), label: runKindLabel(k), current: k === kind })),
        ]} />
      </div>

      <Section title="Runs" description={<>Newest first. Open a run to see each call: step, model, tokens and cost. {USAGE_RUN_PAGE_SIZE} per page.</>}>
        {u.runs.length === 0 ? <Empty data-testid="usage-empty">No model was used in this period.</Empty> : (
          <Table data-testid="usage-runs">
            <thead><tr>
              <th>Run</th><th>Kind</th><th>Started</th><th>Models</th><th className="num">Calls</th>
              <th className="num">Input tokens</th><th className="num">Output tokens</th><th>Other units</th><th className="num">Cost</th>
            </tr></thead>
            <tbody>{u.runs.map((r) => (
              <tr key={r.run_id} data-run={r.run_id}>
                <td className="font-medium">
                  <Link href={`/usage/${r.run_id}`}>{runTitle(r.run_id)}</Link>
                  {r.video_title ? <div className="text-xs text-muted-foreground">{r.video_title}</div> : null}
                </td>
                <td>{runKindLabel(r.run_kind)}<div className="text-xs text-muted-foreground">{r.channel_name}</div></td>
                <td className="whitespace-nowrap">{formatDateTime(r.started)}</td>
                <td className="text-xs">{r.models.join(", ")}</td>
                <td className="num">{r.calls}</td>
                <td className="num" data-input-tokens={r.input_tokens}>{formatCount(r.input_tokens)}</td>
                <td className="num" data-output-tokens={r.output_tokens}>{formatCount(r.output_tokens)}</td>
                <td className="text-xs">{otherUnits(r)}</td>
                <td className="num">{formatUsd(r.charged_usd)}{r.estimated ? <span title="includes calls still running, at their estimate"> *</span> : null}</td>
              </tr>
            ))}</tbody>
          </Table>
        )}
        <Pager path="/usage" params={{ ...periodQuery(choice), kind }} page={page} pageSize={USAGE_RUN_PAGE_SIZE} total={u.totals.runs} noun="runs" />
      </Section>

      <Section title="By model" description="All runs of the period together.">
        {u.models.length === 0 ? <Empty>No model was used in this period.</Empty> : <ModelTable rows={u.models} testId="usage-models" />}
      </Section>
    </Page>
  );
}
