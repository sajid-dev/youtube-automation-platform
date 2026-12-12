"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChannelNamePicker, firstChannelName } from "@/components/channel-name-picker";
import { Button } from "@/components/ui/button";
import { useCan } from "@/components/viewer";
import { channelNameProblem } from "@/lib/channel-name";

// Changes an approved niche's channel name until its channel workflow is created (FR-209), through
// POST /api/actions set_channel_name (forwarded to n8n ui-review-decision; the database checks the name).
// With `force` (FR-210) it sends force_channel_name instead, after a confirmation: the niche, and its
// registered channel, get the new name and slug, and n8n makes a new channel workflow for them.
export function ChannelNameForm({ nicheId, suggestions, current, force = false }: {
  nicheId: number; suggestions: string[]; current: string | null; force?: boolean;
}) {
  const router = useRouter();
  const [name, setName] = useState(firstChannelName(suggestions, current));
  const allowed = useCan("channel_names");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const problem = channelNameProblem(name);
  const unchanged = current !== null && name.trim() === current;

  async function save() {
    if (force && !window.confirm(`Rename the channel to "${name.trim()}"? A new channel workflow is created and published, `
      + "and the old one is archived. The YouTube sign-in is kept.")) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: force ? "force_channel_name" : "set_channel_name", subject_id: nicheId, channel_name: name.trim() }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: data.message ?? (ok ? "Saved." : `Failed (${res.status}).`) });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  if (!allowed) return null;
  return (
    <div className="flex max-w-md flex-col gap-3" data-testid={force ? "force-channel-name-form" : "channel-name-form"}>
      <ChannelNamePicker suggestions={suggestions} initial={current} onChange={setName} />
      <span className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant={force ? "destructive" : "default"} onClick={save} disabled={busy || problem !== null || unchanged}>
          {busy ? (force ? "Renaming…" : "Saving…") : force ? "Force change name" : current ? "Change name" : "Save name"}
        </Button>
        {problem && name.trim() ? <span className="text-sm text-destructive">{problem}</span> : null}
        {message ? <span role="status" className={message.ok ? "text-sm text-success" : "text-sm text-destructive"}>{message.text}</span> : null}
      </span>
    </div>
  );
}
