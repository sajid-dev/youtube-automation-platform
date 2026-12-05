"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

type Decision = "approve_publish_now" | "approve_publish_at" | "approve_keep_private" | "reject";

const CHOICES: { value: Decision; label: string }[] = [
  { value: "approve_publish_now", label: "Approve and publish now" },
  { value: "approve_publish_at", label: "Approve and publish at a time" },
  { value: "approve_keep_private", label: "Approve and keep private" },
  { value: "reject", label: "Reject" },
];

// The review decision of one video through POST /api/decisions (forwarded to n8n ui-review-decision).
// It carries the hashes of the files shown on this page; nothing is chosen in advance (BR-1201).
export function VideoDecision({ videoId, videoSha256, metadataSha256, canApprove, timezone }: {
  videoId: number; videoSha256: string; metadataSha256: string; canApprove: boolean; timezone: string | null;
}) {
  const router = useRouter();
  const [decision, setDecision] = useState<Decision | null>(null);
  const [publishAt, setPublishAt] = useState("");
  const [reason, setReason] = useState("");
  const [synthetic, setSynthetic] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const reasonOk = reason.trim().length >= 3 && reason.trim().length <= 500;
  const ready = decision !== null
    && (decision === "reject" ? reasonOk : canApprove)
    && (decision !== "approve_publish_at" || publishAt.length === 16);

  async function submit() {
    if (!decision) return;
    if (decision === "approve_publish_now" && !window.confirm("Publish this video publicly after the upload?")) return;
    const body: Record<string, unknown> = {
      subject_type: "video", subject_id: videoId, decision, contains_synthetic_media: synthetic,
      video_sha256: videoSha256, metadata_sha256: metadataSha256,
    };
    if (decision === "approve_publish_at") body.publish_at = publishAt;
    if (decision === "reject") body.reason = reason.trim();
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/decisions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; code?: string; message?: string; status?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: data.message ?? (ok ? `Recorded: the video is ${data.status}.` : `Failed (${res.status}).`) });
      // A changed or already decided video: show its current state before anything else is chosen.
      if (ok || data.code === "hash_mismatch" || data.code === "not_pending") {
        setDecision(null);
        router.refresh();
      }
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  return (
    <div className="stack" data-testid="video-decision" data-video-sha256={videoSha256} data-metadata-sha256={metadataSha256}>
      <fieldset className="choices">
        <legend>Decision</legend>
        {CHOICES.map((c) => (
          <label key={c.value}>
            <input type="radio" name="decision" value={c.value} checked={decision === c.value}
              disabled={busy || (c.value !== "reject" && !canApprove)} onChange={() => setDecision(c.value)} />
            {" "}{c.label}
          </label>
        ))}
      </fieldset>
      {decision === "approve_publish_at" ? (
        <label>Publish at ({timezone ?? "timezone not set"})
          {" "}<input type="datetime-local" value={publishAt} onChange={(e) => setPublishAt(e.target.value)} />
        </label>
      ) : null}
      {decision === "reject" ? (
        <label className="wide">Reason (3–500 characters)
          <input type="text" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
        </label>
      ) : (
        <label>
          <input type="checkbox" checked={synthetic} onChange={(e) => setSynthetic(e.target.checked)} />
          {" "}Tell YouTube this video contains altered or synthetic content
        </label>
      )}
      <button type="button" onClick={submit} disabled={busy || !ready}>{busy ? "Working…" : "Record decision"}</button>
      {message ? <p role="status" className={message.ok ? "ok-text" : "error-text"}>{message.text}</p> : null}
    </div>
  );
}
