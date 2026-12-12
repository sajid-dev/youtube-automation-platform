import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { CompliancePanel } from "@/components/compliance-panel";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { VideoDecision } from "@/components/video-decision";
import { formatUsd, intParam, label } from "@/lib/format";
import { driveLink } from "@/server/queries/content";
import { videoReview } from "@/server/queries/review";
import { Empty, Facts, Page, PageHeader, Section, TextBlock } from "@/components/ui/page";

export const metadata: Metadata = { title: "Review video" };
export const dynamic = "force-dynamic";

function Drive({ fileId, text }: { fileId: string | null; text: string }) {
  const url = driveLink(fileId);
  return url ? <a href={url} target="_blank" rel="noreferrer noopener">{text}</a> : <span className="text-muted-foreground">{text} (no Drive link)</span>;
}

export default async function ReviewVideoPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const review = await videoReview(id);
  if (!review) notFound();
  const { video, finalVideo, captions, thumbnails, metadataAsset, metadata: meta, quality, cost, files, compliance } = review;
  const pending = video.status === "ready_for_review";

  return (
    <Page>
      <PageHeader title={meta?.title ?? video.title ?? `Video ${video.id}`} description={
        <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
          <StatusBadge value={video.status} /> {video.channel_name} · {video.format} ·{" "}
          <Link href={`/videos/${video.id}`}>History</Link> · <Link href={`/videos/${video.id}/content`}>Script and scenes</Link>
        </span>} />
      <Section title="Preview">
      {finalVideo ? (
        <div className="flex flex-col gap-2">
          <video controls preload="metadata" data-testid="preview" className={`w-full rounded-xl border bg-black ${video.format === "short" ? "max-w-xs" : "max-w-3xl"}`}>
            <source src={`/api/assets/${finalVideo.id}/file`} type="video/mp4" />
            {captions ? (
              <track kind="captions" src={`/api/assets/${captions.id}/file`} srcLang={video.language} label="Captions"
                default={video.format === "long"} />
            ) : null}
          </video>
          <p className="text-muted-foreground">
            {finalVideo.duration_ms ? `${(finalVideo.duration_ms / 1000).toFixed(1)} seconds · ` : ""}
            <Drive fileId={finalVideo.drive_file_id} text="Open the video in Google Drive" />
          </p>
        </div>
      ) : <Empty>There is no rendered video yet.</Empty>}
      </Section>

      <Section title="Thumbnail">
      {thumbnails.length === 0 ? <Empty>No thumbnail.</Empty> : (
        <div className="flex flex-wrap items-start gap-3">
          {thumbnails.map((t) => (
            // eslint-disable-next-line @next/next/no-img-element -- a local, session-protected file
            <img key={t.id} className="max-h-96 max-w-80 rounded-xl border" src={`/api/assets/${t.id}/file`} alt={t.relative_path} />
          ))}
        </div>
      )}
      </Section>

      <Section title="Metadata">
      {meta ? (
        <Facts data-testid="review-metadata">
          <dt>Title</dt><dd>{meta.title}</dd>
          <dt>Description</dt><dd><TextBlock>{meta.description}</TextBlock></dd>
          <dt>Tags</dt><dd><ul className="flex flex-wrap gap-1.5">{meta.tags.map((t) => <li key={t}><Badge>{t}</Badge></li>)}</ul></dd>
          <dt>Hashtags</dt><dd>{meta.hashtags.join(" ")}</dd>
        </Facts>
      ) : (
        <p className="text-destructive">
          The stored metadata cannot be shown from the local copy, so this video cannot be approved here.{" "}
          <Drive fileId={metadataAsset?.drive_file_id ?? null} text="Open it in Google Drive" />
        </p>
      )}
      </Section>

      <Section title="Quality report">
      {!quality ? <Empty>No quality report available.</Empty> : (
        <>
          <p className={quality.passed ? "text-success" : "text-destructive"}>{quality.passed ? "All checks passed." : "Some checks failed."}</p>
          <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground" data-testid="review-quality">
            {quality.checks.map((c) => (
              <li key={c.name} className={c.passed ? "text-success" : "text-destructive"}>{label(c.name)}: {c.passed ? "passed" : "failed"}</li>
            ))}
          </ul>
        </>
      )}
      </Section>

      <CompliancePanel checks={compliance} />

      <Section title="Cost">
      <p data-testid="review-cost">
        {formatUsd(cost?.total_usd ?? video.spent_usd)} of the {formatUsd(video.cap_usd)} cap for this format.
        {cost ? ` By provider: ${Object.entries(cost.by_provider).map(([p, v]) => `${p} ${formatUsd(v)}`).join(", ") || "none"}.` : ""}
      </p>
      </Section>

      <Section title="Files">
      <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
        {files.map((f) => <li key={f.id}><Drive fileId={f.drive_file_id} text={f.relative_path} /></li>)}
      </ul>
      </Section>

      <Section title="Your decision">
      {!pending ? <p className="text-muted-foreground">This video is not waiting for review; it is {label(video.status)}.</p>
        : finalVideo?.sha256 && metadataAsset?.sha256 ? (
          <VideoDecision videoId={video.id} videoSha256={finalVideo.sha256} metadataSha256={metadataAsset.sha256}
            canApprove={meta !== null} timezone={video.timezone} />
        ) : <p className="text-destructive">The video or its metadata is not stored, so no decision can be recorded.</p>}
      </Section>
    </Page>
  );
}
