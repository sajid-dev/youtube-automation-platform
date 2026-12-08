import Link from "next/link";

import { Card } from "@/components/ui/card";
import { formatDuration } from "@/lib/format";
import { PRODUCTION_STAGES, productionDone, progressHeadline, progressSteps, type ProgressVideo, type Step, type StepState } from "@/lib/progress";
import { cn } from "@/lib/utils";
import type { StageRun } from "@/server/queries/history";

export type SceneCounts = { scenes: number; clip_scenes: number; images: number; clips: number };

const STATE_TEXT: Record<StepState, string> = {
  done: "done", skipped: "skipped", running: "running now", waiting: "waiting for the provider", queued: "next",
  retrying: "will be tried again", failed: "failed", blocked: "blocked", pending: "not started",
};
const DOT: Record<StepState, string> = {
  done: "bg-success", skipped: "bg-input", running: "bg-info animate-pulse motion-reduce:animate-none",
  waiting: "bg-attention animate-pulse motion-reduce:animate-none", queued: "bg-info", retrying: "bg-warning",
  failed: "bg-destructive", blocked: "bg-warning", pending: "border border-input",
};

// What to do about a stop that a setting causes.
const FIXES: Record<string, { text: string; link: string; href: string }> = {
  pricing_missing: { text: "No price is saved for the model in use.", link: "Add one under Prices", href: "/settings?section=prices" },
  voice_not_configured: { text: "The channel has no voice.", link: "Set its voice ID", href: "/settings?section=providers-audio" },
  provider_not_configured: { text: "No provider is set up for this step.", link: "Open the providers", href: "/settings?section=providers" },
};

/** "3 of 8": the files made so far, for the stages that make one per scene. */
function sceneCount(stage: string, c: SceneCounts): string | null {
  if (stage === "images" && c.scenes) return `${c.images} of ${c.scenes}`;
  if (stage === "video_clips" && c.clip_scenes) return `${c.clips} of ${c.clip_scenes}`;
  return null;
}

function StepItem({ step, counts }: { step: Step<StageRun>; counts: SceneCounts }) {
  const { run, state } = step;
  const count = state === "pending" ? null : sceneCount(step.stage, counts);
  const took = state === "done" && run?.started_at && run.finished_at ? formatDuration(run.started_at, run.finished_at) : null;
  const trouble = state === "failed" || state === "blocked" || state === "retrying";
  const fix = trouble && run?.error_code ? FIXES[run.error_code] : undefined;
  const detail = [STATE_TEXT[state], count, took, run && run.attempt > 1 ? `attempt ${run.attempt}` : null].filter(Boolean).join(" · ");
  return (
    <li data-stage={step.stage} data-state={state} aria-current={["running", "waiting", "queued", "retrying", "failed", "blocked"].includes(state) ? "step" : undefined}
      className="flex min-w-0 gap-2.5">
      <span className={cn("mt-1.5 size-2.5 shrink-0 rounded-full", DOT[state])} aria-hidden="true" />
      <span className="flex min-w-0 flex-col">
        <span className={cn("text-sm", state === "pending" ? "text-muted-foreground" : "font-medium")}>{step.name}</span>
        <span className="text-xs text-muted-foreground">{detail}</span>
        {trouble && run?.error_code ? <span className="break-words text-xs text-destructive"><code>{run.error_code}</code> {run.error_message === run.error_code ? "" : run.error_message}</span> : null}
        {fix ? <span className="text-xs">{fix.text} <Link className="underline" href={fix.href}>{fix.link}</Link>.</span> : null}
      </span>
    </li>
  );
}

/** The pipeline of one video: a bar over the production steps, then every step with its state. */
export function PipelineProgress({ video, runs, counts }: { video: ProgressVideo; runs: StageRun[]; counts: SceneCounts }) {
  const steps = progressSteps(video, runs);
  const done = productionDone(steps);
  const total = PRODUCTION_STAGES.length;
  const group = (title: string, list: Step<StageRun>[]) => (
    <div className="flex flex-col gap-3">
      <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
      <ol className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {list.map((s) => <StepItem key={s.stage} step={s} counts={counts} />)}
      </ol>
    </div>
  );
  return (
    <Card className="gap-5 px-5" data-testid="pipeline-progress">
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <span className="font-medium" role="status">{progressHeadline(video)}</span>
          <span className="text-sm text-muted-foreground tabular-nums">{done} of {total} production steps done</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label="Production progress" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
          <div className="h-full rounded-full bg-success transition-[width] duration-500" style={{ width: `${(done / total) * 100}%` }} />
        </div>
      </div>
      {group("Production", steps.slice(0, total))}
      {group("Publishing (after your approval)", steps.slice(total))}
    </Card>
  );
}
