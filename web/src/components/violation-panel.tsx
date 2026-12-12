"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { RefreshWhile } from "@/components/custom-niche-form";
import { StatusMessage } from "@/components/motion";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { Empty, Section } from "@/components/ui/page";
import { useCan } from "@/components/viewer";
import { formatDateTime, label } from "@/lib/format";
import type { ViolationLesson, ViolationReport } from "@/server/queries/violations";

// Violation reports of one uploaded video (spec 029). Everything is plain text; only the policy links, which
// come from the search itself, are links. Every change goes to POST /api/violations (n8n ui-violations).
function useSend() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  async function send(body: Record<string, unknown>) {
    setBusy(true);
    setMessage(null);
    let ok = false;
    try {
      const res = await fetch("/api/violations", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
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
  return { busy, message, send };
}

const textarea = "w-full rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs focus-visible:border-ring focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring md:text-sm";

function ReportForm({ videoId }: { videoId: number }) {
  const { busy, message, send } = useSend();
  const [type, setType] = useState("strike");
  const [notice, setNotice] = useState("");
  const [comment, setComment] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (await send({ action: "report", video_id: videoId, violation_type: type, notice, comment })) {
      setNotice("");
      setComment("");
    }
  }
  return (
    <form onSubmit={submit} className="flex max-w-2xl flex-col gap-3" data-testid="violation-form">
      <Label>Violation type
        <NativeSelect value={type} onChange={(e) => setType(e.target.value)}>
          <option value="strike">Strike</option>
          <option value="restriction">Restriction</option>
          <option value="removal">Removal</option>
          <option value="other">Other</option>
        </NativeSelect>
      </Label>
      <Label>Notice from YouTube
        <textarea className={textarea} rows={4} required minLength={10} maxLength={5000} value={notice} onChange={(e) => setNotice(e.target.value)} />
      </Label>
      <Label>Your comment (optional)
        <Input value={comment} maxLength={1000} onChange={(e) => setComment(e.target.value)} />
      </Label>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={busy || notice.trim().length < 10}>{busy ? "Working…" : "Report and analyze"}</Button>
        <StatusMessage message={message} />
      </div>
    </form>
  );
}

function Lesson({ lesson, allowed }: { lesson: ViolationLesson; allowed: boolean }) {
  const { busy, message, send } = useSend();
  const [text, setText] = useState(lesson.text);
  const [scope, setScope] = useState(lesson.all_channels ? "all" : "channel");
  const state = <span className="inline-flex items-center gap-2"><StatusBadge value={lesson.status} />
    {lesson.status === "approved" ? (lesson.all_channels ? "All channels" : "This channel") : null}</span>;
  if (!allowed) return <li className="flex flex-wrap items-center gap-2">{lesson.text} {state}</li>;
  const id = `lesson-${lesson.id}`;
  return (
    <li className="flex flex-col gap-2" data-lesson={lesson.id}>
      <label className="sr-only" htmlFor={id}>Lesson text</label>
      <textarea id={id} className={textarea} rows={2} minLength={10} maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor={`${id}-scope`}>Where the lesson applies</label>
        <NativeSelect id={`${id}-scope`} className="w-44" value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="channel">This channel</option>
          <option value="all">All channels</option>
        </NativeSelect>
        <Button size="sm" disabled={busy || text.trim().length < 10}
          onClick={() => send({ action: "decide_lesson", lesson_id: lesson.id, decision: "approve", text, scope })}>
          {lesson.status === "approved" ? "Save" : "Approve"}
        </Button>
        {lesson.status === "rejected" ? null : (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => send({ action: "decide_lesson", lesson_id: lesson.id, decision: "reject" })}>
            {lesson.status === "approved" ? "Turn off" : "Reject"}
          </Button>
        )}
        {state}
        <StatusMessage message={message} />
      </div>
    </li>
  );
}

function Report({ report: r, allowed }: { report: ViolationReport; allowed: boolean }) {
  const { busy, message, send } = useSend();
  const x = r.report;
  return (
    <article className="flex flex-col gap-2 rounded-lg border bg-card p-4" data-violation={r.id}>
      <p className="flex flex-wrap items-center gap-2 font-medium">
        {label(r.violation_type)} <StatusBadge value={r.status} />
        <span className="font-normal text-muted-foreground">{formatDateTime(r.created_at)} by {r.reported_by}</span>
      </p>
      <p className="whitespace-pre-wrap text-muted-foreground">{r.notice}</p>
      {r.comment ? <p className="text-muted-foreground">Comment: {r.comment}</p> : null}
      {r.status === "failed" && r.error ? <p className="text-destructive">The analysis failed: {r.error.message} (<code>{r.error.code}</code>)</p> : null}
      {(r.status === "failed" || r.stale) && allowed ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" disabled={busy} onClick={() => send({ action: "retry", report_id: r.id })}>Retry</Button>
          <StatusMessage message={message} />
        </div>
      ) : null}
      {x ? (
        <>
          <h3 className="font-medium">Reported issue</h3>
          <p>{x.issue}</p>
          <h3 className="font-medium">Possible reasons</h3>
          <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
            {x.reasons.map((v, i) => <li key={i}>{v.reason} ({v.where}, {v.likelihood} likelihood)</li>)}
          </ul>
          <h3 className="font-medium">Platform policies</h3>
          {x.policies.length === 0 ? <p className="text-muted-foreground">No official policy page was found.</p> : (
            <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
              {x.policies.map((p, i) => (
                <li key={i}>{p.name}: {p.why}{" "}
                  {p.links.map((l) => <a key={l.url} className="mr-2 break-all" href={l.url} target="_blank" rel="noreferrer noopener">{l.title}</a>)}
                </li>
              ))}
            </ul>
          )}
          <h3 className="font-medium">Recommended corrections</h3>
          <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">{x.corrections.map((c, i) => <li key={i}>{c}</li>)}</ul>
          {x.similar.length > 0 ? (
            <>
              <h3 className="font-medium">Similar earlier violations</h3>
              <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
                {x.similar.map((s) => <li key={s.report_id}><Link href={`/videos/${s.video_id}`}>Video {s.video_id}</Link>: {s.issue}</li>)}
              </ul>
            </>
          ) : null}
        </>
      ) : null}
      {r.lessons.length > 0 ? (
        <>
          <h3 className="font-medium">Lessons to prevent it (they change nothing until approved)</h3>
          <ul className="space-y-3">{r.lessons.map((l) => <Lesson key={`${l.id}-${l.status}-${l.text}`} lesson={l} allowed={allowed} />)}</ul>
        </>
      ) : null}
    </article>
  );
}

export function ViolationPanel({ videoId, reports }: { videoId: number; reports: ViolationReport[] }) {
  const allowed = useCan("review_videos");
  return (
    <Section title="Violations">
      <RefreshWhile running={reports.some((r) => r.status === "analyzing" && !r.stale)} />
      <div className="flex flex-col gap-4" data-testid="violations">
        {reports.length === 0 ? <Empty>No violation has been reported.</Empty> : reports.map((r) => <Report key={r.id} report={r} allowed={allowed} />)}
        {allowed ? <ReportForm videoId={videoId} /> : null}
      </div>
    </Section>
  );
}
