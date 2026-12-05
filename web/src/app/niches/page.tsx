import type { Metadata } from "next";
import Link from "next/link";

import { ActionButton } from "@/components/action-button";
import { StatusBadge } from "@/components/status-badge";
import { enumParam, formatDateTime, label } from "@/lib/format";
import { listNiches, NICHE_STATUSES, scoreList } from "@/server/queries/niches";

export const metadata: Metadata = { title: "Niches" };
export const dynamic = "force-dynamic";

export default async function NichesPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const status = enumParam((await searchParams).status, NICHE_STATUSES);
  const niches = await listNiches(status);
  return (
    <>
      <h1>Niches</h1>
      <div className="actions">
        <ActionButton body={{ action: "run_niche_discovery" }} label="Run niche discovery"
          confirm="Start a niche discovery run now? It uses the niche discovery budget." />
      </div>
      <form className="filters" method="get" role="search" aria-label="Filter niches">
        <label>Status
          <select name="status" defaultValue={status ?? ""}>
            <option value="">All</option>
            {NICHE_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
          </select>
        </label>
        <button type="submit">Filter</button>
        <Link href="/niches">Clear</Link>
      </form>
      {niches.length === 0 ? <p className="muted">No niches match. Run niche discovery to get recommendations.</p> : (
        <div className="table-wrap">
          <table data-testid="niches">
            <thead>
              <tr><th>Niche</th><th>Status</th><th>Overall</th><th>Scores (D / C / O / F / M)</th><th>Risk flags</th>
                <th>Evidence</th><th>Channels</th><th>Updated</th></tr>
            </thead>
            <tbody>
              {niches.map((n) => (
                <tr key={n.id} data-niche-id={n.id} data-status={n.status}>
                  <td><Link href={`/niches/${n.id}`}>{n.name}</Link></td>
                  <td><StatusBadge value={n.status} /></td>
                  <td>{n.overall_score.toFixed(1)}</td>
                  <td className="nowrap">{scoreList(n.scores).map((s) => s.score ?? "—").join(" / ")}</td>
                  <td>{n.risk_flags.length ? n.risk_flags.map(label).join(", ") : "none"}</td>
                  <td>{n.evidence_count}</td><td>{n.channel_count}</td>
                  <td className="nowrap">{formatDateTime(n.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
