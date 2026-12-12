"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { StatusMessage } from "@/components/motion";
import { Button } from "@/components/ui/button";
import { Check } from "@/components/ui/input";
import { PERMISSION_INFO, PERMISSIONS, type Permission } from "@/lib/permissions";

// One account's permissions on the Users page (FR-1719): a checkbox per task, saved together through
// POST /api/users (n8n ui-users), and enable / disable. n8n and the database check every change again.
export function UserAccess({ userId, permissions, status }: { userId: number; permissions: Permission[]; status: "active" | "disabled" }) {
  const router = useRouter();
  const [chosen, setChosen] = useState<Set<Permission>>(new Set(permissions));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const changed = chosen.size !== permissions.length || permissions.some((p) => !chosen.has(p));

  async function send(body: Record<string, unknown>, done: string) {
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/users", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_id: userId, ...body }) });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: ok ? done : data.message ?? `Failed (${res.status}).` });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  const toggle = (p: Permission) => setChosen((s) => { const n = new Set(s); if (n.has(p)) n.delete(p); else n.add(p); return n; });
  return (
    <div className="flex flex-col gap-3">
      <fieldset className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2 lg:grid-cols-4" disabled={busy}>
        <legend className="sr-only">Permissions</legend>
        {PERMISSIONS.map((p) => (
          <label key={p} className="flex items-center gap-2 text-sm" title={PERMISSION_INFO[p].detail}>
            <Check name={p} checked={chosen.has(p)} onChange={() => toggle(p)} data-permission={p} />
            {PERMISSION_INFO[p].label}
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => send({ permissions: [...chosen].sort() }, "Permissions saved.")} disabled={busy || !changed}
          data-testid="save-permissions">Save permissions</Button>
        <Button size="sm" variant="outline" onClick={() => setChosen(new Set(PERMISSIONS))} disabled={busy}>Select all</Button>
        <Button size="sm" variant="outline" onClick={() => setChosen(new Set())} disabled={busy}>View only</Button>
        {status === "active" ? (
          <Button size="sm" variant="destructive" className="ml-auto" disabled={busy}
            onClick={() => { if (window.confirm("Disable this account? It is signed out and can no longer sign in.")) void send({ status: "disabled" }, "Account disabled."); }}>
            Disable account
          </Button>
        ) : (
          <Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => send({ status: "active" }, "Account enabled.")}>
            Enable account
          </Button>
        )}
        <StatusMessage message={message} />
      </div>
    </div>
  );
}
