"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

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
    <span className="inline-flex flex-wrap items-center gap-2" data-decision={`${subjectType}-${subjectId}`}>
      <Button size="sm" onClick={() => decide("approve")} disabled={busy}>{busy ? "Working…" : approveLabel}</Button>
      {rejecting ? (
        <>
          <label className="sr-only" htmlFor={`reason-${subjectType}-${subjectId}`}>Reason for rejecting</label>
          <Input id={`reason-${subjectType}-${subjectId}`} value={reason} maxLength={500} className="h-8 w-56"
            placeholder="Reason (3–500 characters)" onChange={(e) => setReason(e.target.value)} />
          <Button size="sm" variant="destructive" onClick={() => decide("reject")} disabled={busy || !reasonOk}>Confirm reject</Button>
          <Button size="sm" variant="ghost" onClick={() => setRejecting(false)} disabled={busy}>Cancel</Button>
        </>
      ) : (
        <Button size="sm" variant="outline" onClick={() => setRejecting(true)} disabled={busy}>Reject…</Button>
      )}
      {message ? <span role="status" className={message.ok ? "text-sm text-success" : "text-sm text-destructive"}>{message.text}</span> : null}
    </span>
  );
}
