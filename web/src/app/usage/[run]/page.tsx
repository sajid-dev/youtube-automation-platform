import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { StatusBadge } from "@/components/status-badge";
import { Empty, Page, PageHeader, Section, Stat, Stats } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { ModelTable } from "@/components/usage-tables";
import { formatDateTime, formatDuration, formatUsd, label } from "@/lib/format";
import { formatCount, otherUnits, runIdParam, runKindLabel, runTitle } from "@/lib/usage";
import { usageRun } from "@/server/queries/usage";

export const dynamic = "force-dynamic";

export async function generateMetadata({ params }: { params: Promise<{ run: string }> }): Promise<Metadata> {
  const run = runIdParam((await params).run);
  return { title: run ? `Model usage · ${runTitle(run)}` : "Model usage" };
}

// FR-1412: one run's paid calls, in order, with the step, model, tokens and cost of each.
export default async function UsageRunPage({ params }: { params: Promise<{ run: string }> }) {
  const runId = runIdParam((await params).run);
  if (runId === undefined) notFound();
  const r = await usageRun(runId);
  const first = r?.calls[0];
  const last = r?.calls.at(-1);
  if (!r || !first || !last) notFound();
  const kind = runId.startsWith("nd-") ? "niche_discovery" : runId.startsWith("cn-") ? "channel_names"
    : r.videoId !== null ? "video" : runId.startsWith("day-") ? "unlinked" : "other";
  return (
    <Page>
      <PageHeader title={runTitle(runId)}
        description={<>
          {runKindLabel(kind)} · {first.channel_name} · {formatDateTime(first.created_at)} to{" "}
          {formatDateTime(last.settled_at ?? last.created_at)} ({formatDuration(first.created_at, last.settled_at ?? last.created_at)})
          {r.videoId !== null ? <> · <Link href={`/videos/${r.videoId}`}>video {r.videoId}{r.video?.title ? `: ${r.video.title}` : ""}</Link></> : null}
          {" "}· <Link href="/usage">all runs</Link>
        </>} />

      <Stats className="xl:grid-cols-5" data-testid="run-totals">
        <Stat label="Model calls" value={formatCount(r.totals.calls)} icon="usage" tone="blue" testId="run-calls" />
        <Stat label="Input tokens" value={formatCount(r.totals.input_tokens)} icon="upload" tone="purple" testId="run-input-tokens" />
        <Stat label="Output tokens" value={formatCount(r.totals.output_tokens)} icon="events" tone="teal" testId="run-output-tokens" />
        <Stat label="Other units" value={<span className="text-base">{otherUnits(r.totals)}</span>} icon="topics" tone="amber" />
        <Stat label="Cost" value={formatUsd(r.totals.charged_usd)} icon="money" tone="green" testId="run-cost"
          detail={r.totals.estimated ? `${r.totals.estimated} running, at estimate` : undefined} />
      </Stats>

      <Section title="Calls" description={<>In order. Tokens are the provider&apos;s reported usage; while a call is still running its
        reservation estimate is shown (marked <em>est.</em>). Cost is the actual cost, or the estimate where none was reported.</>}>
        <Table data-testid="run-calls-table">
          <thead><tr>
            <th>#</th><th>Time</th><th>Step</th><th>Model</th><th className="num">Attempt</th><th>Status</th>
            <th className="num">Input tokens</th><th className="num">Output tokens</th><th>Other units</th>
            <th className="num">Estimated</th><th className="num">Actual</th>
          </tr></thead>
          <tbody>{r.calls.map((c, i) => (
            <tr key={c.id} data-cost-entry={c.id}>
              <td className="num text-muted-foreground">{i + 1}</td>
              <td className="whitespace-nowrap">{formatDateTime(c.created_at)}
                <div className="text-xs text-muted-foreground">{formatDuration(c.created_at, c.settled_at)}</div></td>
              <td>{c.step ? <code>{c.step}</code> : "—"}
                <div className="text-xs text-muted-foreground">{label(c.capability)}{c.route ? ` · route ${c.route}` : ""}</div></td>
              <td>{c.model}<div className="text-xs text-muted-foreground">{c.provider}</div></td>
              <td className="num">{c.attempt}</td>
              <td><StatusBadge value={c.status} /></td>
              <td className="num" data-input-tokens={c.input_tokens}>{formatCount(c.input_tokens)}{c.units_estimated ? " est." : ""}</td>
              <td className="num" data-output-tokens={c.output_tokens}>{formatCount(c.output_tokens)}{c.units_estimated ? " est." : ""}</td>
              <td className="text-xs">{otherUnits(c)}</td>
              <td className="num">{formatUsd(c.estimated_usd)}</td>
              <td className="num">{c.actual_usd === null ? "—" : formatUsd(c.actual_usd)}{c.is_estimated_actual ? <span title="priced from the units, not reported by the provider"> *</span> : null}</td>
            </tr>
          ))}</tbody>
        </Table>
      </Section>

      <Section title="By model">
        <ModelTable rows={r.models} testId="run-models" />
      </Section>

      {r.events.length ? (
        <Section title="Run events">
          <Table data-testid="run-events">
            <thead><tr><th>Time</th><th>Level</th><th>Type</th><th>Message</th></tr></thead>
            <tbody>{r.events.map((e) => (
              <tr key={e.id}><td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</td><td><StatusBadge value={e.level} /></td>
                <td><code>{e.type}</code></td><td>{e.message ?? "—"}</td></tr>
            ))}</tbody>
          </Table>
        </Section>
      ) : r.videoId === null ? <Empty>No events recorded for this run.</Empty> : null}
    </Page>
  );
}
