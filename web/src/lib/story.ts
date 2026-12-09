// A story is a video up to its storyboard (FR-1722): topic, research, script, script check, storyboard.

import { progressSteps, type ProgressRun, type ProgressVideo, type Step } from "@/lib/progress";

export const STORY_STAGES = ["topic_select", "research", "script_write", "script_check", "storyboard"] as const;

export type StoryState = "waiting_approval" | "writing" | "stopped" | "approved" | "rejected";

export const STORY_STATE_LABEL: Record<StoryState, string> = {
  waiting_approval: "Waiting for your approval", writing: "Being written", stopped: "Stopped", approved: "Approved", rejected: "Rejected",
};

/** One or two words, for the list and its filter. */
export const STORY_STATE_SHORT: Record<StoryState, string> = {
  waiting_approval: "Waiting", writing: "Writing", stopped: "Stopped", approved: "Approved", rejected: "Rejected",
};

/** The script file as reading blocks: its metadata header left out, "#" lines as headings. Plain text only. */
export function scriptBlocks(file: string): { heading: boolean; text: string }[] {
  return file.replace(/^---\n[\s\S]*?\n---\n/, "").split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean)
    .map((b) => ({ heading: b.startsWith("#"), text: b.replace(/^#+\s*/, "") }));
}

export function storyState(s: { status: string; story_approved_at: unknown; skip_reason: string | null }): StoryState {
  if (s.status === "story_review") return "waiting_approval";
  if (s.status === "abandoned" || s.skip_reason?.startsWith("Story rejected:")) return "rejected";
  if (s.story_approved_at) return "approved";
  return s.status === "planned" || s.status === "producing" ? "writing" : "stopped";
}

/** The five story steps with their states. */
export function storySteps<R extends ProgressRun>(video: ProgressVideo, runs: readonly R[]): Step<R>[] {
  return progressSteps(video, runs).slice(0, STORY_STAGES.length);
}
