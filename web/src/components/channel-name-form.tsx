"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChannelNamePicker, firstChannelName } from "@/components/channel-name-picker";
import { Button } from "@/components/ui/button";
import { channelNameProblem } from "@/lib/channel-name";

// Changes an approved niche's channel name until a channel is registered for it (FR-209), through
// POST /api/actions set_channel_name (forwarded to n8n ui-review-decision; the database checks the name).
export function ChannelNameForm({ nicheId, suggestions, current }: { nicheId: number; suggestions: string[]; current: string | null }) {
  const router = useRouter();
  const [name, setName] = useState(firstChannelName(suggestions, current));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const problem = channelNameProblem(name);
  const unchanged = current !== null && name.trim() === current;

  async function save() {
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "set_channel_name", subject_id: nicheId, channel_name: name.trim() }),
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

  return (
    <div className="flex max-w-md flex-col gap-3" data-testid="channel-name-form">
      <ChannelNamePicker suggestions={suggestions} initial={current} onChange={setName} />
      <span className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={save} disabled={busy || problem !== null || unchanged}>
          {busy ? "Saving…" : current ? "Change name" : "Save name"}
        </Button>
        {problem && name.trim() ? <span className="text-sm text-destructive">{problem}</span> : null}
        {message ? <span role="status" className={message.ok ? "text-sm text-success" : "text-sm text-destructive"}>{message.text}</span> : null}
      </span>
    </div>
  );
}
