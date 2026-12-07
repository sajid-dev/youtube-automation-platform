"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { m, StatusMessage } from "@/components/motion";
import { buttonVariants } from "@/components/ui/button";
import { useCan } from "@/components/viewer";

type Control = { action: string; title: string; detail: string; label: string; confirm?: string; secondary?: boolean };

// Operations controls (FR-1712). Each one is POST /api/operations, carried out by n8n ui-operations.
export function OperationsControls({ paused }: { paused: boolean }) {
  const controls: Control[] = [
    paused
      ? { action: "resume_production", title: "Production is paused", detail: "Scheduled production, housekeeping and the daily authorization check are stopped.", label: "Resume production" }
      : { action: "pause_production", title: "Production is running", detail: "The tick claims videos every 2 minutes. Pausing stops new work; running stages finish.", label: "Pause production", confirm: "Pause all scheduled production?", secondary: true },
    { action: "run_daily_plan", title: "Today's plan", detail: "Plans today's videos now. Running it again adds nothing.", label: "Run today's plan", secondary: true },
    { action: "check_all_channels", title: "Channel authorizations", detail: "Checks Drive and every channel's YouTube sign-in in the background.", label: "Check all channels", secondary: true },
    { action: "run_housekeeping", title: "Housekeeping", detail: "Reminders, unsent mail, expired leases, old working files and the disk check.", label: "Run housekeeping", secondary: true },
    { action: "request_backup", title: "Database backup", detail: "The backup service takes a backup of both databases within about a minute.", label: "Back up now", secondary: true },
  ];
  return <div className="divide-y" data-testid="operations-controls">{controls.map((c) => <ControlRow key={c.action} control={c} />)}</div>;
}

function ControlRow({ control }: { control: Control }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const allowed = useCan("run_operations");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  async function run() {
    if (control.confirm && !window.confirm(control.confirm)) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/operations", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: control.action }) });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string; plan?: { created: number; already_planned: boolean } };
      const ok = res.ok && data.ok !== false;
      const plan = data.plan ? (data.plan.already_planned ? " The plan already existed." : ` ${data.plan.created} video(s) planned.`) : "";
      setMessage({ ok, text: (data.message ?? (ok ? "Done." : `Failed (${res.status}).`)) + plan });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-4 first:pt-0 last:pb-0" data-action={control.action}>
      <div className="flex min-w-0 flex-1 basis-64 flex-col gap-0.5">
        <p className="font-medium">{control.title}</p>
        <p className="text-muted-foreground">{control.detail}</p>
      </div>
      <span className="inline-flex flex-wrap items-center justify-end gap-3">
        <StatusMessage message={message} />
        {allowed ? <m.button type="button" className={buttonVariants({ variant: control.secondary ? "outline" : "default" })} onClick={run} disabled={busy} whileTap={{ scale: 0.97 }}>
          {busy ? "Working…" : control.label}
        </m.button> : <span className="text-sm text-muted-foreground">View only</span>}
      </span>
    </div>
  );
}
