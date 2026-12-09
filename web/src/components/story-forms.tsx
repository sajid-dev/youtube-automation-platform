"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { StatusMessage } from "@/components/motion";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { useCan } from "@/components/viewer";

type Message = { ok: boolean; text: string } | null;

// One POST /api/stories (forwarded to n8n ui-stories); the page re-reads the database afterwards.
function useStoryAction() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message>(null);
  async function send(body: Record<string, unknown>): Promise<boolean> {
    setBusy(true);
    setMessage(null);
    let ok = false;
    try {
      const res = await fetch("/api/stories", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      ok = res.ok && data.ok !== false;
      setMessage({ ok, text: data.message ?? (ok ? "Done." : `Failed (${res.status}).`) });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
    return ok;
  }
  return { busy, message, send, refuse: (text: string) => setMessage({ ok: false, text }) };
}

/** How many stories to write, for one channel. */
export function CreateStories({ channels, selected }: {
  channels: { id: number; display_name: string; ready: boolean; allowed_formats: string[] }[]; selected?: number;
}) {
  const allowed = useCan("produce_videos");
  const ready = channels.filter((c) => c.ready);
  const [channel, setChannel] = useState(String(ready.find((c) => c.id === selected)?.id ?? ready[0]?.id ?? ""));
  const [short, setShort] = useState("1");
  const [long, setLong] = useState("0");
  const { busy, message, send, refuse } = useStoryAction();
  const current = ready.find((c) => String(c.id) === channel);
  const has = (f: string) => current?.allowed_formats.includes(f) ?? false;

  if (!allowed) return null;
  if (ready.length === 0) return <p className="text-sm text-muted-foreground">No active channel with a verified authorization yet.</p>;
  function create() {
    const s = has("short") ? Number(short || 0) : 0;
    const l = has("long") ? Number(long || 0) : 0;
    if (![s, l].every((n) => Number.isInteger(n) && n >= 0) || s + l < 1 || s + l > 10) return refuse("Ask for 1 to 10 stories at a time.");
    void send({ action: "create_stories", channel_id: Number(channel), short: s, long: l });
  }
  return (
    <div className="flex flex-wrap items-end gap-3 rounded-xl border bg-card px-5 py-4 shadow-xs" data-testid="create-stories">
      <label className="flex min-w-48 flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">Channel</span>
        <NativeSelect value={channel} onChange={(e) => setChannel(e.target.value)}>
          {ready.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}
        </NativeSelect>
      </label>
      {has("short") ? (
        <label className="flex w-28 flex-col gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">Short stories</span>
          <Input type="number" min={0} max={10} inputMode="numeric" value={short} onChange={(e) => setShort(e.target.value)} />
        </label>
      ) : null}
      {has("long") ? (
        <label className="flex w-28 flex-col gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">Long stories</span>
          <Input type="number" min={0} max={10} inputMode="numeric" value={long} onChange={(e) => setLong(e.target.value)} />
        </label>
      ) : null}
      <Button onClick={create} disabled={busy}>{busy ? "Working…" : "Create stories"}</Button>
      <StatusMessage message={message} />
    </div>
  );
}

/** Approve a story, send it back with notes, or reject it. */
export function StoryDecision({ videoId }: { videoId: number }) {
  const allowed = useCan("review_videos");
  const [notes, setNotes] = useState("");
  const { busy, message, send, refuse } = useStoryAction();
  if (!allowed) return null;
  const withNotes = (action: "request_story_changes" | "reject_story") => {
    if (notes.trim().length < 3) return refuse("Write what is wrong first (at least 3 characters).");
    if (action === "reject_story" && !window.confirm("Reject this story? No video will be made from it.")) return;
    void send({ action, video_id: videoId, [action === "reject_story" ? "reason" : "notes"]: notes.trim() });
  };
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card px-5 py-4 shadow-xs" data-testid="story-decision">
      <label className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">Notes (needed to ask for changes or reject)</span>
        <textarea rows={3} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)}
          className="min-w-0 rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs focus-visible:border-ring focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring md:text-sm" />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => void send({ action: "approve_story", video_id: videoId })} disabled={busy}>Approve story</Button>
        <Button variant="outline" onClick={() => withNotes("request_story_changes")} disabled={busy}>Request changes</Button>
        <Button variant="destructive" onClick={() => withNotes("reject_story")} disabled={busy}>Reject</Button>
        <StatusMessage message={message} />
      </div>
    </div>
  );
}
