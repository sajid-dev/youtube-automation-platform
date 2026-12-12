// Where a video is in the pipeline (FR-1607): one step per stage, in the order of the stage_name enum, worked out
// from the video's status, its current stage and its stage runs. Pure functions, shared by the pages and tests.

export const PRODUCTION_STAGES = ["topic_select", "research", "script_write", "script_check", "storyboard", "images",
  "video_clips", "voiceover", "captions", "thumbnail", "metadata", "render", "validate", "compliance",
  "package", "review_request"] as const;
export const PUBLISHING_STAGES = ["upload", "publish"] as const;
const STAGES: readonly string[] = [...PRODUCTION_STAGES, ...PUBLISHING_STAGES];

const STAGE_NAMES: Record<string, string> = {
  topic_select: "Topic", research: "Research", script_write: "Script", script_check: "Script check", storyboard: "Storyboard",
  images: "Images", video_clips: "Video clips", voiceover: "Voiceover", captions: "Captions", thumbnail: "Thumbnail",
  metadata: "Title and description", render: "Render", validate: "Quality check", compliance: "Content check", package: "Package",
  review_request: "Review request", upload: "Upload", publish: "Publish",
};
export const stageName = (stage: string) => STAGE_NAMES[stage] ?? stage.replace(/_/g, " ");

export type StepState = "done" | "skipped" | "running" | "waiting" | "queued" | "retrying" | "failed" | "blocked" | "pending";
export type ProgressVideo = { status: string; current_stage: string | null };
export type ProgressRun = { id: number; stage: string; status: string };
export type Step<R> = { stage: string; name: string; state: StepState; run?: R };

// Statuses whose production is complete, and those in which the pipeline still moves by itself.
const PRODUCED = new Set(["ready_for_review", "rejected", "approved", "publishing", "published"]);
const MOVING = new Set(["producing", "approved", "publishing"]);
export const isMoving = (status: string) => status === "planned" || MOVING.has(status);

function currentState(status: string, run: string | undefined): StepState {
  if (MOVING.has(status)) {
    if (run === "running" || run === "waiting") return run;
    return run === "failed" || run === "budget_blocked" ? "retrying" : "queued";
  }
  if (status === "budget_blocked") return "blocked";
  return status === "failed" || status === "quality_failed" ? "failed" : "pending";
}

export function progressSteps<R extends ProgressRun>(video: ProgressVideo, runs: readonly R[]): Step<R>[] {
  const latest = new Map<string, R>();
  for (const r of runs) if ((latest.get(r.stage)?.id ?? -1) < r.id) latest.set(r.stage, r);
  const current = video.current_stage ? STAGES.indexOf(video.current_stage) : -1;
  return STAGES.map((stage, i) => {
    const run = latest.get(stage);
    const finished: StepState = run?.status === "skipped" ? "skipped" : "done";
    let state: StepState = "pending";
    if (video.status === "published" || (PRODUCED.has(video.status) && i < PRODUCTION_STAGES.length)) state = finished;
    // Waiting for the Operator's decision, or rejected: nothing after production happens.
    else if (video.status === "ready_for_review" || video.status === "rejected") state = "pending";
    // Waiting for the story to be approved: the five story steps are done, nothing after them has started.
    else if (video.status === "story_review") state = i < current ? finished : "pending";
    else if (i < current) state = finished;
    // Runs of later stages are from before the video was sent back: they are done again.
    else if (i === current) state = currentState(video.status, run?.status);
    return { stage, name: stageName(stage), state, run: state === "pending" ? undefined : run };
  });
}

/** Finished production steps, for the bar. */
export function productionDone(steps: readonly Step<unknown>[]): number {
  return steps.slice(0, PRODUCTION_STAGES.length).filter((s) => s.state === "done" || s.state === "skipped").length;
}

/** One line saying where the video is. */
export function progressHeadline(video: ProgressVideo): string {
  const at = video.current_stage ? stageName(video.current_stage) : null;
  const step = video.current_stage ? STAGES.indexOf(video.current_stage) + 1 : 0;
  switch (video.status) {
    case "planned": return "Not started yet";
    case "producing": return at ? `Step ${step} of ${PRODUCTION_STAGES.length}: ${at}` : "Starting";
    case "story_review": return "Story ready. Waiting for your approval";
    case "ready_for_review": return "Produced. Waiting for your review";
    case "approved": return "Approved. Waiting to be uploaded";
    case "publishing": return at ? `Publishing: ${at}` : "Publishing";
    case "published": return "Published";
    case "rejected": return "Rejected in review";
    case "budget_blocked": return `Blocked by the budget${at ? ` at ${at}` : ""}`;
    case "failed": return `Failed${at ? ` at ${at}` : ""}`;
    case "quality_failed": return `Quality check failed${at ? ` at ${at}` : ""}`;
    default: return video.status.replace(/_/g, " ");
  }
}
