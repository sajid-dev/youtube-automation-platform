// Model usage page helpers (FR-1412): runs, their kinds, and the units of a paid call in words.
// Pure functions, shared by the pages and their tests.

import { RANGES } from "@/lib/charts";

// The same ranges as Trends: 7 days up to three years.
export const USAGE_RANGES = RANGES;
export type UsageRange = (typeof USAGE_RANGES)[number];

// model_usage.run_kind: what a run is (the view derives it from the run key, the video or the day).
export const RUN_KINDS = ["niche_discovery", "channel_names", "video", "other", "unlinked"] as const;
export type RunKind = (typeof RUN_KINDS)[number];

const KIND_LABEL: Record<RunKind, string> = {
  niche_discovery: "Niche discovery", channel_names: "Channel names", video: "Video production",
  other: "Other run", unlinked: "Not linked to a run",
};

export function runKindLabel(kind: string): string {
  return KIND_LABEL[kind as RunKind] ?? kind;
}

/** A run as a person reads it: the run key, "Video 12", or "Calls of 2026-12-06" for calls without a run. */
export function runTitle(runId: string): string {
  const video = /^video-(\d+)$/.exec(runId);
  if (video) return `Video ${video[1]}`;
  const day = /^day-(\d{4}-\d{2}-\d{2})$/.exec(runId);
  if (day) return `Calls of ${day[1]} without a run`;
  return runId;
}

/** The run id of the URL (/usage/[run]): run keys, video-<id> or day-<date>; anything else is refused. */
export function runIdParam(value: unknown): string | undefined {
  return typeof value === "string" && /^[a-z0-9][a-z0-9-]{0,99}$/.test(value) ? value : undefined;
}

const count = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

/** Whole numbers with separators ("115,417"); "—" for nothing. */
export function formatCount(value: number | string | null | undefined): string {
  const n = Number(value ?? 0);
  return Number.isFinite(n) && n !== 0 ? count.format(n) : "—";
}

export type UsageUnits = {
  input_tokens: number; output_tokens: number; embed_tokens: number; web_searches: number; tts_chars: number;
  images: number; video_seconds: number;
};

/** What a call used besides its input and output tokens, in words ("5 web searches, 2 images"). */
export function otherUnits(u: Partial<UsageUnits>): string {
  const parts: string[] = [];
  const add = (n: number | undefined, one: string, many: string) => {
    const v = Number(n ?? 0);
    if (v) parts.push(`${count.format(v)} ${v === 1 ? one : many}`);
  };
  add(u.embed_tokens, "embedding token", "embedding tokens");
  add(u.web_searches, "web search", "web searches");
  add(u.tts_chars, "voice character", "voice characters");
  add(u.images, "image", "images");
  add(u.video_seconds, "video second", "video seconds");
  return parts.join(", ") || "—";
}
