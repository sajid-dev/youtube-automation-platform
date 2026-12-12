import "server-only";

import type { Period } from "@/lib/period";
import type { RunKind, UsageUnits } from "@/lib/usage";
import { query, queryOne } from "@/server/db";

// Model usage read model (FR-1412, contracts/web-app.md /usage): every paid call from the model_usage view
// (one row per cost entry, with tokens and other units), grouped by run. Read-only; computed on each visit.
// Calls never sent (released) are listed in a run but not counted.

// estimated: calls still running, counted at their reservation estimate.
export type UsageTotals = UsageUnits & { calls: number; charged_usd: number; estimated: number };

// Runs per page, newest first.
export const USAGE_RUN_PAGE_SIZE = 50;

export type UsageRunRow = UsageTotals & {
  run_id: string; run_kind: RunKind; started: Date; ended: Date; channel_name: string; video_id: number | null;
  video_title: string | null; models: string[];
};

export type UsageModelRow = UsageTotals & { provider: string; model: string; capability: string };

export type UsageCall = UsageUnits & {
  id: number; created_at: Date; settled_at: Date | null; status: string; channel_name: string; video_id: number | null;
  stage: string | null; attempt: number; capability: string; provider: string; model: string; route: string | null;
  step: string | null; units_estimated: boolean; estimated_usd: number; actual_usd: number | null; charged_usd: number;
  is_estimated_actual: boolean;
};

export type RunEvent = { id: number; occurred_at: Date; level: string; type: string; message: string | null };

// Sums of one group of model_usage rows; released calls (never sent) are not counted.
const SUMS = `
  count(*) FILTER (WHERE mu.status <> 'released') AS calls,
  sum(mu.input_tokens) AS input_tokens, sum(mu.output_tokens) AS output_tokens, sum(mu.embed_tokens) AS embed_tokens,
  sum(mu.web_searches) AS web_searches, sum(mu.tts_chars) AS tts_chars, sum(mu.images) AS images,
  sum(mu.video_seconds) AS video_seconds, coalesce(sum(mu.charged_usd) FILTER (WHERE mu.status <> 'released'), 0) AS charged_usd,
  count(*) FILTER (WHERE mu.units_estimated) AS estimated`;

// $1, $2 = the period's start (included) and end (excluded), by when the call was reserved; $3 = run kind or '' for all.
const RANGE = `mu.created_at >= $1 AND mu.created_at < $2 AND ($3 = '' OR mu.run_kind = $3)`;

export async function usagePage(period: Period, kind: RunKind | undefined, page = 1) {
  const params = [period.start, period.end, kind ?? ""];
  const [totals, models, runs] = await Promise.all([
    queryOne<UsageTotals & { runs: number }>(`SELECT ${SUMS}, count(DISTINCT mu.run_id) AS runs FROM model_usage mu WHERE ${RANGE}`, params),
    query<UsageModelRow>(
      `SELECT mu.provider, mu.model, mu.capability, ${SUMS}
         FROM model_usage mu WHERE ${RANGE}
        GROUP BY 1, 2, 3 ORDER BY charged_usd DESC, mu.model`, params),
    query<UsageRunRow>(
      `SELECT mu.run_id, min(mu.run_kind) AS run_kind, min(mu.created_at) AS started,
              max(coalesce(mu.settled_at, mu.created_at)) AS ended, min(mu.channel_name) AS channel_name,
              max(mu.video_id) AS video_id, max(v.title) AS video_title,
              array_agg(DISTINCT mu.model ORDER BY mu.model) AS models, ${SUMS}
         FROM model_usage mu LEFT JOIN videos v ON v.id = mu.video_id
        WHERE ${RANGE}
        GROUP BY mu.run_id ORDER BY started DESC, mu.run_id LIMIT $4 OFFSET $5`,
      [...params, USAGE_RUN_PAGE_SIZE, (page - 1) * USAGE_RUN_PAGE_SIZE]),
  ]);
  return { totals: totals!, models, runs };
}

export async function usageRun(runId: string) {
  const calls = await query<UsageCall>(
    `SELECT mu.id, mu.created_at, mu.settled_at, mu.status, mu.channel_name, mu.video_id, mu.stage, mu.attempt,
            mu.capability, mu.provider, mu.model, mu.route, mu.step, mu.units_estimated, mu.input_tokens, mu.output_tokens,
            mu.embed_tokens, mu.web_searches, mu.tts_chars, mu.images, mu.video_seconds, mu.estimated_usd, mu.actual_usd,
            mu.charged_usd, mu.is_estimated_actual
       FROM model_usage mu WHERE mu.run_id = $1 ORDER BY mu.created_at, mu.id`, [runId]);
  if (calls.length === 0) return null;
  const videoId = calls.find((c) => c.video_id !== null)?.video_id ?? null;
  const [totals, models, video, events] = await Promise.all([
    queryOne<UsageTotals>(`SELECT ${SUMS} FROM model_usage mu WHERE mu.run_id = $1`, [runId]),
    query<UsageModelRow>(
      `SELECT mu.provider, mu.model, mu.capability, ${SUMS}
         FROM model_usage mu WHERE mu.run_id = $1 GROUP BY 1, 2, 3 ORDER BY charged_usd DESC, mu.model`, [runId]),
    videoId === null ? Promise.resolve(null)
      : queryOne<{ title: string | null; status: string }>(`SELECT title, status::text AS status FROM videos WHERE id = $1`, [videoId]),
    // A run outside a video: its own events (started, finished or failed), found by the run key.
    query<RunEvent>(
      `SELECT id, occurred_at, level::text AS level, type, message FROM events
        WHERE data ->> 'run_key' = $1 ORDER BY occurred_at, id LIMIT 50`, [runId]),
  ]);
  return { calls, totals: totals!, models, videoId, video, events };
}
