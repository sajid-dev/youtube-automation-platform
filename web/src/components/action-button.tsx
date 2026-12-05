"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

// Sends one operator action to POST /api/actions (forwarded to n8n ui-review-decision) and shows
// the answer. The button never changes data itself; n8n does, and the page re-reads the database.
export function ActionButton({ body, label, confirm, secondary }: {
  body: Record<string, unknown>; label: string; confirm?: string; secondary?: boolean;
}) {
  const router = useRouter();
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

  return (
    <span className="action">
      <button type="button" className={secondary ? "secondary" : undefined} onClick={run} disabled={busy}>
        {busy ? "Working…" : label}
      </button>
      {message ? (
        <span role="status" className={message.ok ? "ok-text" : "error-text"}>
          {message.text}
        </span>
      ) : null}
    </span>
  );
}
