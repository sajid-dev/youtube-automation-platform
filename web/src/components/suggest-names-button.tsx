"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { useCan } from "@/components/viewer";
import type { NameRequest } from "@/server/queries/niches";

// Asks the AI for more channel names for a niche (FR-209) through POST /api/actions suggest_channel_names.
// n8n answers at once and main-niche-names works in the background, so while a request runs the page is
// re-read every few seconds until the names (or the failure) arrive.
export function SuggestNamesButton({ nicheId, request }: { nicheId: number; request: NameRequest | null }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const allowed = useCan("channel_names");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const running = request?.state === "running";

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => router.refresh(), 3000);
    return () => window.clearInterval(id);
  }, [running, router]);

  async function ask() {
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "suggest_channel_names", subject_id: nicheId }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      const ok = res.ok && data.ok !== false;
      setMessage(ok ? null : { ok, text: data.message ?? `Failed (${res.status}).` });
      router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  let status: string | null = null;
  if (running) status = "Asking the AI for names…";
  else if (request?.state === "done") status = request.added?.length ? `Added ${request.added.length} new name${request.added.length === 1 ? "" : "s"}.` : "The AI gave no new free names; try again.";
  else if (request?.state === "failed") status = `The last request failed: ${request.error ?? "unknown error"}.`;

  if (!allowed) return null;
  return (
    <span className="flex flex-wrap items-center gap-2" data-testid="suggest-names" data-state={request?.state ?? "none"}>
      <Button size="sm" variant="outline" onClick={ask} disabled={busy || running}>
        {busy ? "Asking…" : "Suggest more names"}
      </Button>
      {status ? <span role="status" className={request?.state === "failed" ? "text-sm text-destructive" : "text-sm text-muted-foreground"}>{status}</span> : null}
      {message ? <span role="alert" className="text-sm text-destructive">{message.text}</span> : null}
    </span>
  );
}
