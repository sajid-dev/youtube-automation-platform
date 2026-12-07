"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { m, StatusMessage } from "@/components/motion";
import { buttonVariants } from "@/components/ui/button";
import { useCan } from "@/components/viewer";
import { permissionFor } from "@/lib/permissions";

// Sends one operator action to POST /api/actions (forwarded to n8n ui-review-decision) and shows
// the answer. The button never changes data itself; n8n does, and the page re-reads the database.
export function ActionButton({ body, label, confirm, secondary }: {
  body: Record<string, unknown>; label: string; confirm?: string; secondary?: boolean;
}) {
  const router = useRouter();
  const allowed = useCan(permissionFor("action", body));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function run() {
    if (confirm && !window.confirm(confirm)) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: data.message ?? (ok ? "Done." : `Failed (${res.status}).`) });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  if (!allowed) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <m.button type="button" className={buttonVariants({ variant: secondary ? "outline" : "default" })} onClick={run} disabled={busy} whileTap={{ scale: 0.97 }}>
        {busy ? "Working…" : label}
      </m.button>
      <StatusMessage message={message} />
    </span>
  );
}
