"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChannelNamePicker, firstChannelName } from "@/components/channel-name-picker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCan } from "@/components/viewer";
import { permissionFor } from "@/lib/permissions";
import { channelNameProblem } from "@/lib/channel-name";

// Approve / reject one niche or niche-to-channel link through POST /api/decisions (forwarded to n8n
// ui-review-decision, which records the approval and the status change). A rejection needs a reason.
// With `channelNames` (niches, FR-209) Approve first asks for the channel name and sends it along.
export function DecisionButtons({ subjectType, subjectId, approveLabel = "Approve", approveConfirm, channelNames, open = false }: {
  subjectType: "niche" | "channel_link"; subjectId: number; approveLabel?: string; approveConfirm?: string;
  channelNames?: { suggestions: string[]; current: string | null };
  /** The name choices show at once (the niche page) instead of after pressing Approve. */
  open?: boolean;
}) {
  const router = useRouter();
  const allowed = useCan(permissionFor("decision", { subject_type: subjectType }));
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [naming, setNaming] = useState(open);
  const [channelName, setChannelName] = useState(firstChannelName(channelNames?.suggestions ?? [], channelNames?.current));
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function decide(decision: "approve" | "reject") {
    if (decision === "approve" && channelNames && !naming) {
      setRejecting(false);
      // Names can have been added since this button first appeared ("Suggest more names"): start from today's.
      setChannelName(firstChannelName(channelNames.suggestions, channelNames.current));
      setNaming(true);
      return;
    }
    if (decision === "approve" && !channelNames && approveConfirm && !window.confirm(approveConfirm)) return;
    const body: Record<string, unknown> = { subject_type: subjectType, subject_id: subjectId, decision };
    if (decision === "reject") body.reason = reason.trim();
    if (decision === "approve" && channelNames) body.channel_name = channelName.trim();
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
        setNaming(open);
        router.refresh();
      }
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  // A viewer still reads the names.
  if (!allowed) return open ? <span>{channelNames?.suggestions.join(" · ") || "none yet"}</span> : null;
  const reasonOk = reason.trim().length >= 3 && reason.trim().length <= 500;
  const nameProblem = channelNameProblem(channelName);
  const reject = rejecting ? (
    <>
      <label className="sr-only" htmlFor={`reason-${subjectType}-${subjectId}`}>Reason for rejecting</label>
      <Input id={`reason-${subjectType}-${subjectId}`} value={reason} maxLength={500} className="h-8 w-56"
        placeholder="Reason (3–500 characters)" onChange={(e) => setReason(e.target.value)} />
      <Button size="sm" variant="destructive" onClick={() => decide("reject")} disabled={busy || !reasonOk}>Confirm reject</Button>
      <Button size="sm" variant="ghost" onClick={() => setRejecting(false)} disabled={busy}>Cancel</Button>
    </>
  ) : (
    <Button size="sm" variant="outline" onClick={() => setRejecting(true)} disabled={busy}>Reject…</Button>
  );
  if (naming) {
    return (
      <span className="inline-flex max-w-md flex-col gap-2 rounded-lg border bg-card p-3" data-decision={`${subjectType}-${subjectId}`}>
        <ChannelNamePicker suggestions={channelNames?.suggestions ?? []} initial={channelNames?.current} onChange={setChannelName} />
        <span className="text-xs text-muted-foreground">You can change the name until a channel is registered for the niche.</span>
        <span className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => decide("approve")} disabled={busy || nameProblem !== null}>
            {busy ? "Working…" : "Approve with this name"}
          </Button>
          {open ? reject : <Button size="sm" variant="ghost" onClick={() => { setNaming(false); setMessage(null); }} disabled={busy}>Cancel</Button>}
          {nameProblem && channelName.trim() ? <span className="text-sm text-destructive">{nameProblem}</span> : null}
        </span>
        {message ? <span role="status" className={message.ok ? "text-sm text-success" : "text-sm text-destructive"}>{message.text}</span> : null}
      </span>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2" data-decision={`${subjectType}-${subjectId}`}>
      <Button size="sm" onClick={() => decide("approve")} disabled={busy}>{busy ? "Working…" : approveLabel}</Button>
      {reject}
      {message ? <span role="status" className={message.ok ? "text-sm text-success" : "text-sm text-destructive"}>{message.text}</span> : null}
    </span>
  );
}
