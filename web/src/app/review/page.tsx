import type { Metadata } from "next";
import Link from "next/link";

import { DecisionButtons } from "@/components/decision-buttons";
import { StatusBadge } from "@/components/status-badge";
import { formatDateTime, label } from "@/lib/format";
import { reviewQueue } from "@/server/queries/niches";
import { listStories } from "@/server/queries/stories";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Review" };
export const dynamic = "force-dynamic";

export default async function ReviewPage() {
  const [{ niches, nicheTotal, links, videos, videoTotal }, allStories] = await Promise.all([reviewQueue(), listStories()]);
  // listStories() puts the waiting ones first (at most 100 in all).
  const stories = allStories.filter((s) => s.status === "story_review");
  return (
    <Page>
      <PageHeader title="Review" description="Nothing here is decided automatically: every niche, channel link, story and video waits for you." />
      <Section title={<>Stories waiting for approval ({stories.length})</>}>
      {stories.length === 0 ? <Empty>No story is waiting for approval.</Empty> : (
        <Table data-testid="review-stories">
            <thead><tr><th>Channel</th><th>Format</th><th>Story</th><th>Waiting since</th></tr></thead>
            <tbody>
              {stories.map((s) => (
                <tr key={s.id} data-video-id={s.id}>
                  <td>{s.channel_name}</td><td>{s.format}</td>
                  <td><Link href={`/stories/${s.id}`}>{s.title ?? `Story ${s.id}`}</Link></td>
                  <td className="whitespace-nowrap">{formatDateTime(s.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title={<>Videos ready for review ({videoTotal})</>}
        description={videoTotal > videos.length ? <>The {videos.length} waiting longest. <Link href="/videos?status=ready_for_review">All {videoTotal} on the Videos page</Link>.</> : undefined}>
      {videos.length === 0 ? <Empty>No video is waiting for review.</Empty> : (
        <Table data-testid="review-videos">
            <thead><tr><th>Channel</th><th>Day</th><th>Format</th><th>Title</th><th>Waiting since</th></tr></thead>
            <tbody>
              {videos.map((v) => (
                <tr key={v.id} data-video-id={v.id}>
                  <td>{v.channel_name}</td><td className="whitespace-nowrap">{v.production_date}</td><td>{v.format}</td>
                  <td><Link href={`/review/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                  <td className="whitespace-nowrap">{formatDateTime(v.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title={<>Recommended niches ({nicheTotal})</>}
        description={nicheTotal > niches.length ? <>The {niches.length} best scored. <Link href="/niches?status=recommended">All {nicheTotal} on the Niches page</Link>.</> : undefined}>
      {niches.length === 0 ? <Empty>No niche is waiting for a decision.</Empty> : (
        <Table data-testid="review-niches">
            <thead><tr><th>Niche</th><th className="num">Overall</th><th>Risk flags</th><th className="num">Evidence</th><th>Decision</th></tr></thead>
            <tbody>
              {niches.map((n) => (
                <tr key={n.id} data-niche-id={n.id}>
                  <td className="font-medium"><Link href={`/niches/${n.id}`}>{n.name}</Link></td><td className="num">{n.overall_score.toFixed(1)}</td>
                  <td>{n.risk_flags.length ? n.risk_flags.map(label).join(", ") : "none"}</td><td className="num">{n.evidence_count}</td>
                  <td><DecisionButtons subjectType="niche" subjectId={n.id}
                    channelNames={{ suggestions: n.channel_name_suggestions, current: n.channel_name }} /></td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title={<>Niche-to-channel links ({links.length})</>}>
      {links.length === 0 ? <Empty>No channel link is waiting for a decision.</Empty> : (
        <Table data-testid="review-links">
            <thead><tr><th>Channel</th><th>Niche</th><th>Niche status</th><th>Decision</th></tr></thead>
            <tbody>
              {links.map((l) => (
                <tr key={l.channel_id} data-channel-id={l.channel_id}>
                  <td><Link href={`/channels/${l.channel_id}`}>{l.channel_name}</Link></td>
                  <td><Link href={`/niches/${l.niche_id}`}>{l.niche_name}</Link></td>
                  <td><StatusBadge value={l.niche_status} /></td>
                  <td>{l.niche_status === "approved"
                    ? <DecisionButtons subjectType="channel_link" subjectId={l.channel_id} approveLabel="Approve link" />
                    : <span className="text-muted-foreground">Decide the niche first.</span>}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>
    </Page>
  );
}
