import type { Metadata } from "next";
import Link from "next/link";

import { DecisionButtons } from "@/components/decision-buttons";
import { StatusBadge } from "@/components/status-badge";
import { formatDateTime, label } from "@/lib/format";
import { reviewQueue } from "@/server/queries/niches";

export const metadata: Metadata = { title: "Review" };
export const dynamic = "force-dynamic";

export default async function ReviewPage() {
  const { niches, links, videos } = await reviewQueue();
  return (
    <>
      <h1>Review</h1>
      <p className="muted">Nothing here is decided automatically: every niche, channel link and video waits for you.</p>

      <h2>Videos ready for review ({videos.length})</h2>
      {videos.length === 0 ? <p className="muted">No video is waiting for review.</p> : (
        <div className="table-wrap">
          <table data-testid="review-videos">
            <thead><tr><th>Channel</th><th>Day</th><th>Format</th><th>Title</th><th>Waiting since</th></tr></thead>
            <tbody>
              {videos.map((v) => (
                <tr key={v.id} data-video-id={v.id}>
                  <td>{v.channel_name}</td><td className="nowrap">{v.production_date}</td><td>{v.format}</td>
                  <td><Link href={`/review/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                  <td className="nowrap">{formatDateTime(v.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Recommended niches ({niches.length})</h2>
      {niches.length === 0 ? <p className="muted">No niche is waiting for a decision.</p> : (
        <div className="table-wrap">
          <table data-testid="review-niches">
            <thead><tr><th>Niche</th><th>Overall</th><th>Risk flags</th><th>Evidence</th><th>Decision</th></tr></thead>
            <tbody>
              {niches.map((n) => (
                <tr key={n.id} data-niche-id={n.id}>
                  <td><Link href={`/niches/${n.id}`}>{n.name}</Link></td><td>{n.overall_score.toFixed(1)}</td>
                  <td>{n.risk_flags.length ? n.risk_flags.map(label).join(", ") : "none"}</td><td>{n.evidence_count}</td>
                  <td><DecisionButtons subjectType="niche" subjectId={n.id}
                    approveConfirm="Approve this niche? Channels can then be linked to it and produce content." /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2>Niche-to-channel links ({links.length})</h2>
      {links.length === 0 ? <p className="muted">No channel link is waiting for a decision.</p> : (
        <div className="table-wrap">
          <table data-testid="review-links">
            <thead><tr><th>Channel</th><th>Niche</th><th>Niche status</th><th>Decision</th></tr></thead>
            <tbody>
              {links.map((l) => (
                <tr key={l.channel_id} data-channel-id={l.channel_id}>
                  <td><Link href={`/channels/${l.channel_id}`}>{l.channel_name}</Link></td>
                  <td><Link href={`/niches/${l.niche_id}`}>{l.niche_name}</Link></td>
                  <td><StatusBadge value={l.niche_status} /></td>
                  <td>{l.niche_status === "approved"
                    ? <DecisionButtons subjectType="channel_link" subjectId={l.channel_id} approveLabel="Approve link" />
                    : <span className="muted">Decide the niche first.</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
