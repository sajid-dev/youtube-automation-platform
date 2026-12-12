import type { Metadata } from "next";
import Link from "next/link";

import { ActionButton } from "@/components/action-button";
import { CustomNicheForm } from "@/components/custom-niche-form";
import { StatusBadge } from "@/components/status-badge";
import { enumParam, formatDateTime, label, pageParam } from "@/lib/format";
import { latestResearch, listNiches, NICHE_PAGE_SIZE, NICHE_STATUSES, scoreList } from "@/server/queries/niches";
import { Pager } from "@/components/pager";
import { FilterBar, FilterField } from "@/components/ui/filters";
import { NativeSelect } from "@/components/ui/input";
import { Empty, Page, PageHeader } from "@/components/ui/page";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Niches" };
export const dynamic = "force-dynamic";

export default async function NichesPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const status = enumParam(sp.status, NICHE_STATUSES);
  const page = pageParam(sp.page);
  const [{ rows: niches, total }, research] = await Promise.all([listNiches(status, page), latestResearch()]);
  return (
    <Page>
      <PageHeader title="Niches" description="Recommended niches and their scores. Approve one before channels can be linked to it."
        actions={<ActionButton body={{ action: "run_niche_discovery" }} label="Run niche discovery"
          confirm="Start a niche discovery run now? It uses the niche discovery budget." />} />
      <CustomNicheForm request={research} />
      <FilterBar label="Filter niches" clearHref="/niches">
        <FilterField label="Status">
          <NativeSelect name="status" defaultValue={status ?? ""}>
            <option value="">All</option>
            {NICHE_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
          </NativeSelect>
        </FilterField>
      </FilterBar>
      {niches.length === 0 ? <Empty>No niches match. Run niche discovery to get recommendations.</Empty> : (
        <Table data-testid="niches">
          <thead>
            <tr><th>Niche</th><th>Status</th><th className="num">Overall</th><th>Scores (D / C / O / F / M)</th><th>Risk flags</th>
              <th>Channel name</th><th className="num">Evidence</th><th className="num">Channels</th><th>Updated</th></tr>
          </thead>
          <tbody>
            {niches.map((n) => (
              <tr key={n.id} data-niche-id={n.id} data-status={n.status}>
                <td className="font-medium"><Link href={`/niches/${n.id}`}>{n.name}</Link></td>
                <td><StatusBadge value={n.status} /></td>
                <td className="num">{n.overall_score.toFixed(1)}</td>
                <td className="whitespace-nowrap">{scoreList(n.scores).map((s) => s.score ?? "—").join(" / ")}</td>
                <td>{n.risk_flags.length ? n.risk_flags.map(label).join(", ") : "none"}</td>
                <td>{n.channel?.display_name ?? n.channel_name ?? <span className="text-muted-foreground">—</span>}</td>
                <td className="num">{n.evidence_count}</td><td className="num">{n.channel_count}</td>
                <td className="whitespace-nowrap">{formatDateTime(n.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pager path="/niches" params={{ status }} page={page} pageSize={NICHE_PAGE_SIZE} total={total} noun="niches" />
    </Page>
  );
}
