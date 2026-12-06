"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { AnimatePresence, FADE, m } from "@/components/motion";
import { StatusBadge } from "@/components/status-badge";
import { formatUsd, label } from "@/lib/format";

export type VideoRow = {
  id: number; production_date: string; slot_number: number; channel_slug: string; format: string; title: string | null;
  status: string; current_stage: string | null; spent_usd: number;
};
type Result = { video_id: number; ok: boolean; status?: string | null; message?: string | null };

const STOPPED = new Set(["failed", "quality_failed", "budget_blocked"]);
const MAX = 50;

// Video list with bulk retry / abandon of stopped videos (FR-1715). Approvals are never bulk: only
// stopped videos can be selected, and each is handled by n8n exactly like the single action.
export function VideoTable({ videos }: { videos: VideoRow[] }) {
  const router = useRouter();
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<{ ok: boolean; text: string; items: Result[] } | null>(null);
  const stoppable = videos.filter((v) => STOPPED.has(v.status));
  const toggle = (id: number) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else if (n.size < MAX) n.add(id); return n; });
  const allOn = stoppable.length > 0 && stoppable.every((v) => selected.has(v.id));

  async function run(action: "retry_videos" | "abandon_videos") {
    const ids = [...selected];
    if (action === "abandon_videos" && !window.confirm(`Abandon ${ids.length} video(s)? They will not be produced.`)) return;
    setBusy(true);
    try {
      const res = await fetch("/api/operations", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, subject_ids: ids }) });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string; results?: Result[] };
      const items = data.results ?? [];
      const done = items.filter((r) => r.ok).length;
      setResults({ ok: res.ok && data.ok !== false, items,
        text: data.results ? `${done} of ${items.length} ${action === "retry_videos" ? "will be retried" : "abandoned"}.` : data.message ?? `Failed (${res.status}).` });
      if (res.ok) { setSelected(new Set()); router.refresh(); }
    } catch {
      setResults({ ok: false, text: "The web application did not answer.", items: [] });
    }
    setBusy(false);
  }

  return (
    <>
      <div className="table-wrap">
        <table data-testid="video-list">
          <thead><tr>
            <th>{stoppable.length ? (
              <input type="checkbox" aria-label="Select every stopped video on this page" checked={allOn}
                onChange={() => setSelected(allOn ? new Set() : new Set(stoppable.slice(0, MAX).map((v) => v.id)))} />
            ) : <span className="visually-hidden">Select</span>}</th>
            <th>ID</th><th>Date</th><th>Slot</th><th>Channel</th><th>Format</th><th>Title</th><th>Status</th><th>Stage</th><th className="num">Spent</th>
          </tr></thead>
          <tbody>
            {videos.map((v) => (
              <tr key={v.id} data-video-id={v.id}>
                <td>{STOPPED.has(v.status) ? (
                  <input type="checkbox" aria-label={`Select video ${v.id}`} checked={selected.has(v.id)} onChange={() => toggle(v.id)} />
                ) : null}</td>
                <td>{v.id}</td><td className="nowrap">{v.production_date}</td><td>{v.slot_number}</td>
                <td>{v.channel_slug}</td><td>{v.format}</td>
                <td><Link href={`/videos/${v.id}`}>{v.title ?? `Video ${v.id}`}</Link></td>
                <td><StatusBadge value={v.status} /></td><td>{label(v.current_stage)}</td><td className="num">{formatUsd(v.spent_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <AnimatePresence initial={false}>
        {selected.size > 0 ? (
          <m.div key="bulk" className="bulk-bar" data-testid="bulk-bar" role="region" aria-label="Selected videos"
            initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 8, transition: { duration: 0.12 } }} transition={FADE}>
            <strong>{selected.size} selected</strong>
            <button type="button" onClick={() => run("retry_videos")} disabled={busy}>{busy ? "Working…" : "Retry selected"}</button>
            <button type="button" className="danger" onClick={() => run("abandon_videos")} disabled={busy}>Abandon selected</button>
            <button type="button" className="ghost" onClick={() => setSelected(new Set())} disabled={busy}>Clear</button>
          </m.div>
        ) : null}
      </AnimatePresence>
      <AnimatePresence initial={false}>
        {results ? (
          <m.div key={results.text} className="panel" role="status" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={FADE}>
            <p className={results.ok ? "ok-text" : "error-text"}>{results.text}</p>
            {results.items.some((r) => !r.ok) ? (
              <ul className="results">{results.items.filter((r) => !r.ok).map((r) => <li key={r.video_id}>Video {r.video_id}: {r.message}</li>)}</ul>
            ) : null}
          </m.div>
        ) : null}
      </AnimatePresence>
    </>
  );
}
