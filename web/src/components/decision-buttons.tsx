"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

// Approve / reject one niche or niche-to-channel link through POST /api/decisions (forwarded to n8n
// ui-review-decision, which records the approval and the status change). A rejection needs a reason.
export function DecisionButtons({ subjectType, subjectId, approveLabel = "Approve", approveConfirm }: {
  subjectType: "niche" | "channel_link"; subjectId: number; approveLabel?: string; approveConfirm?: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function decide(decision: "approve" | "reject") {
    if (decision === "approve" && approveConfirm && !window.confirm(approveConfirm)) return;
    const body: Record<string, unknown> = { subject_type: subjectType, subject_id: subjectId, decision };
    if (decision === "reject") body.reason = reason.trim();
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/decisions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string; status?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: data.message ?? (ok ? `Recorded: ${data.status ?? decision}.` : `Failed (${res.status}).`) });
      if (ok) {
        setRejecting(false);
        router.refresh();
      }
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  const reasonOk = reason.trim().length >= 3 && reason.trim().length <= 500;
  return (
    <span className="action" data-decision={`${subjectType}-${subjectId}`}>
      <button type="button" onClick={() => decide("approve")} disabled={busy}>{busy ? "Working…" : approveLabel}</button>
      {rejecting ? (
        <>
          <label className="visually-hidden" htmlFor={`reason-${subjectType}-${subjectId}`}>Reason for rejecting</label>
          <input id={`reason-${subjectType}-${subjectId}`} type="text" value={reason} maxLength={500}
            placeholder="Reason (3–500 characters)" onChange={(e) => setReason(e.target.value)} />
          <button type="button" className="secondary" onClick={() => decide("reject")} disabled={busy || !reasonOk}>Confirm reject</button>
          <button type="button" className="secondary" onClick={() => setRejecting(false)} disabled={busy}>Cancel</button>
        </>
      ) : (
        <button type="button" className="secondary" onClick={() => setRejecting(true)} disabled={busy}>Reject…</button>
      )}
      {message ? <span role="status" className={message.ok ? "ok-text" : "error-text"}>{message.text}</span> : null}
    </span>
  );
}
