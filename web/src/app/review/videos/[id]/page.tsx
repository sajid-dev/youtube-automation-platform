import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { StatusBadge } from "@/components/status-badge";
import { VideoDecision } from "@/components/video-decision";
import { formatUsd, intParam, label } from "@/lib/format";
import { driveLink } from "@/server/queries/content";
import { videoReview } from "@/server/queries/review";

export const metadata: Metadata = { title: "Review video" };
export const dynamic = "force-dynamic";

function Drive({ fileId, text }: { fileId: string | null; text: string }) {
  const url = driveLink(fileId);
  return url ? <a href={url} target="_blank" rel="noreferrer noopener">{text}</a> : <span className="muted">{text} (no Drive link)</span>;
}

export default async function ReviewVideoPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const review = await videoReview(id);
  if (!review) notFound();
  const { video, finalVideo, captions, thumbnails, metadataAsset, metadata: meta, quality, cost, files } = review;
  const pending = video.status === "ready_for_review";

  return (
    <>
      <h1>{meta?.title ?? video.title ?? `Video ${video.id}`}</h1>
      <p>
        <StatusBadge value={video.status} /> {video.channel_name} · {video.format} ·{" "}
        <Link href={`/videos/${video.id}`}>History</Link> · <Link href={`/videos/${video.id}/content`}>Script and scenes</Link>
      </p>

      <h2>Preview</h2>
      {finalVideo ? (
        <div className={`player player-${video.format}`}>
          <video controls preload="metadata" data-testid="preview">
            <source src={`/api/assets/${finalVideo.id}/file`} type="video/mp4" />
            {captions ? (
              <track kind="captions" src={`/api/assets/${captions.id}/file`} srcLang={video.language} label="Captions"
                default={video.format === "long"} />
            ) : null}
          </video>
          <p className="muted">
            {finalVideo.duration_ms ? `${(finalVideo.duration_ms / 1000).toFixed(1)} seconds · ` : ""}
            <Drive fileId={finalVideo.drive_file_id} text="Open the video in Google Drive" />
          </p>
        </div>
      ) : <p className="muted">There is no rendered video yet.</p>}

      <h2>Thumbnail</h2>
      {thumbnails.length === 0 ? <p className="muted">No thumbnail.</p> : (
        <div className="thumbs">
          {thumbnails.map((t) => (
            // eslint-disable-next-line @next/next/no-img-element -- a local, session-protected file
            <img key={t.id} src={`/api/assets/${t.id}/file`} alt={t.relative_path} />
          ))}
        </div>
      )}

      <h2>Metadata</h2>
      {meta ? (
        <dl className="facts" data-testid="review-metadata">
          <dt>Title</dt><dd>{meta.title}</dd>
          <dt>Description</dt><dd><pre className="text">{meta.description}</pre></dd>
          <dt>Tags</dt><dd><ul className="tags">{meta.tags.map((t) => <li key={t}>{t}</li>)}</ul></dd>
          <dt>Hashtags</dt><dd>{meta.hashtags.join(" ")}</dd>
        </dl>
      ) : (
        <p className="error-text">
          The stored metadata cannot be shown from the local copy, so this video cannot be approved here.{" "}
          <Drive fileId={metadataAsset?.drive_file_id ?? null} text="Open it in Google Drive" />
        </p>
      )}

      <h2>Quality report</h2>
      {!quality ? <p className="muted">No quality report available.</p> : (
        <>
          <p>{quality.passed ? "All checks passed." : "Some checks failed."}</p>
          <ul data-testid="review-quality">
            {quality.checks.map((c) => (
              <li key={c.name} className={c.passed ? "ok-text" : "error-text"}>{label(c.name)}: {c.passed ? "passed" : "failed"}</li>
            ))}
          </ul>
        </>
      )}

      <h2>Cost</h2>
      <p data-testid="review-cost">
        {formatUsd(cost?.total_usd ?? video.spent_usd)} of the {formatUsd(video.cap_usd)} cap for this format.
        {cost ? ` By provider: ${Object.entries(cost.by_provider).map(([p, v]) => `${p} ${formatUsd(v)}`).join(", ") || "none"}.` : ""}
      </p>

      <h2>Files</h2>
      <ul>
        {files.map((f) => <li key={f.id}><Drive fileId={f.drive_file_id} text={f.relative_path} /></li>)}
      </ul>

      <h2>Your decision</h2>
      {!pending ? <p className="muted">This video is not waiting for review; it is {label(video.status)}.</p>
        : finalVideo?.sha256 && metadataAsset?.sha256 ? (
          <VideoDecision videoId={video.id} videoSha256={finalVideo.sha256} metadataSha256={metadataAsset.sha256}
            canApprove={meta !== null} timezone={video.timezone} />
        ) : <p className="error-text">The video or its metadata is not stored, so no decision can be recorded.</p>}
    </>
  );
}
