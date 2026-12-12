import "server-only";

import { config } from "@/server/config";
import { query, queryOne } from "@/server/db";

// Workflow status read model (FR-1607, FR-1704, FR-1709). Reads the application tables only; never
// the n8n REST API. Every SQL statement is parameterized; the optional channel filter is applied in
// SQL so a filtered view cannot contain another channel's rows. Pages using it render per request.

export const VIDEO_STATUSES = ["planned", "producing", "story_review", "budget_blocked", "quality_failed", "failed", "skipped",
  "ready_for_review", "rejected", "approved", "publishing", "published", "abandoned"] as const;
export const ATTENTION_STATUSES = ["failed", "quality_failed", "budget_blocked"] as const;
export const VIDEO_FORMATS = ["short", "long"] as const;

export type VideoSummary = {
  id: number;
  channel_id: number;
  channel_slug: string;
  channel_name: string;
  production_date: string;
  slot_number: number;
  format: string;
  status: string;
  current_stage: string | null;
  title: string | null;
  spent_usd: number;
  estimated_cost_usd: number | null;
  failure_reason: string | null;
  updated_at: Date;
};

const VIDEO_COLUMNS = `
  v.id, v.channel_id, c.slug AS channel_slug, c.display_name AS channel_name,
  to_char(v.production_date, 'YYYY-MM-DD') AS production_date, v.slot_number, v.format::text AS format,
  v.status::text AS status, v.current_stage::text AS current_stage, coalesce(v.title, t.title) AS title,
  v.spent_usd, v.estimated_cost_usd, v.failure_reason, v.updated_at`;

const VIDEO_FROM = `
  FROM videos v
  JOIN channels c ON c.id = v.channel_id
  LEFT JOIN topics t ON t.id = v.topic_id`;

export type DailyPlan = { plan_date: string; status: string; total_slots: number; mix: unknown; notes: string | null };

export async function statusSummary(date: string, channelId?: number) {
  const params = [date, channelId ?? null];
  const [plan, byStatus, videos] = await Promise.all([
    queryOne<DailyPlan>(
      `SELECT to_char(plan_date, 'YYYY-MM-DD') AS plan_date, status, total_slots, mix, notes
         FROM daily_plans WHERE plan_date = $1::date`, [date]),
    query<{ status: string; count: number }>(
      `SELECT v.status::text AS status, count(*) AS count FROM videos v
        WHERE v.production_date = $1::date AND ($2::bigint IS NULL OR v.channel_id = $2::bigint)
        GROUP BY 1 ORDER BY 1`, params),
    query<VideoSummary>(
      `SELECT ${VIDEO_COLUMNS} ${VIDEO_FROM}
        WHERE v.production_date = $1::date AND ($2::bigint IS NULL OR v.channel_id = $2::bigint)
        ORDER BY v.slot_number, v.id`, params),
  ]);
  return { date, plan, byStatus, videos };
}

export type VideoFilters = { channelId?: number; date?: string; status?: string; format?: string; q?: string; page?: number; stopped?: boolean };
export const VIDEO_PAGE_SIZE = 50;

const VIDEO_WHERE = `
      WHERE ($1::bigint IS NULL OR v.channel_id = $1::bigint)
        AND ($2::date IS NULL OR v.production_date = $2::date)
        AND ($3::text IS NULL OR v.status::text = $3::text)
        AND ($4::text IS NULL OR v.format::text = $4::text)
        AND ($5::text IS NULL OR coalesce(v.title, t.title, '') ILIKE '%' || $5 || '%' OR v.id::text = $5)
        AND (NOT $6::boolean OR v.status::text IN ('failed', 'quality_failed', 'budget_blocked'))`;

export async function listVideos(filters: VideoFilters): Promise<{ rows: VideoSummary[]; total: number }> {
  const params = [filters.channelId ?? null, filters.date ?? null, filters.status ?? null, filters.format ?? null,
    filters.q ?? null, filters.stopped === true];
  const [rows, count] = await Promise.all([
    query<VideoSummary>(
      `SELECT ${VIDEO_COLUMNS} ${VIDEO_FROM} ${VIDEO_WHERE}
        ORDER BY v.production_date DESC, v.slot_number, v.id
        LIMIT $7 OFFSET $8`, [...params, VIDEO_PAGE_SIZE, ((filters.page ?? 1) - 1) * VIDEO_PAGE_SIZE]),
    queryOne<{ total: number }>(`SELECT count(*) AS total ${VIDEO_FROM} ${VIDEO_WHERE}`, params),
  ]);
  return { rows, total: count!.total };
}

export type RunningStage = {
  stage_run_id: number; video_id: number; channel_slug: string; title: string | null; stage: string; attempt: number;
  status: string; started_at: Date | null; poll_after: Date | null; n8n_execution_id: string | null;
};
export type HeldLease = {
  video_id: number; channel_slug: string; title: string | null; status: string; current_stage: string | null;
  lease_owner: string; lease_expires_at: Date | null; expired: boolean;
};
export type FailedStage = {
  stage_run_id: number; video_id: number; channel_slug: string; title: string | null; stage: string; attempt: number;
  error_code: string | null; error_message: string | null; retryable: boolean | null; finished_at: Date | null;
  n8n_execution_id: string | null;
};

export async function activeWork(failureLimit = 30) {
  const [running, leases, failures] = await Promise.all([
    query<RunningStage>(
      `SELECT sr.id AS stage_run_id, v.id AS video_id, c.slug AS channel_slug, coalesce(v.title, t.title) AS title,
              sr.stage::text AS stage, sr.attempt, sr.status::text AS status, sr.started_at, sr.poll_after,
              sr.n8n_execution_id
         FROM stage_runs sr JOIN videos v ON v.id = sr.video_id JOIN channels c ON c.id = v.channel_id
         LEFT JOIN topics t ON t.id = v.topic_id
        WHERE sr.status IN ('running', 'waiting')
        ORDER BY sr.started_at NULLS LAST, sr.id`),
    query<HeldLease>(
      `SELECT v.id AS video_id, c.slug AS channel_slug, coalesce(v.title, t.title) AS title, v.status::text AS status,
              v.current_stage::text AS current_stage, v.lease_owner, v.lease_expires_at,
              (v.lease_expires_at IS NOT NULL AND v.lease_expires_at < now()) AS expired
         FROM videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id
        WHERE v.lease_owner IS NOT NULL
        ORDER BY v.lease_expires_at NULLS LAST, v.id`),
    query<FailedStage>(
      `SELECT sr.id AS stage_run_id, v.id AS video_id, c.slug AS channel_slug, coalesce(v.title, t.title) AS title,
              sr.stage::text AS stage, sr.attempt, sr.error_code, sr.error_message, sr.retryable, sr.finished_at,
              sr.n8n_execution_id
         FROM stage_runs sr JOIN videos v ON v.id = sr.video_id JOIN channels c ON c.id = v.channel_id
         LEFT JOIN topics t ON t.id = v.topic_id
        WHERE sr.status = 'failed'
        ORDER BY sr.finished_at DESC NULLS LAST, sr.id DESC
        LIMIT $1`, [failureLimit]),
  ]);
  return { running, leases, failures };
}

export type StageWorkflows = Record<string, string>;

export async function stageWorkflows(): Promise<StageWorkflows> {
  const row = await queryOne<{ value: unknown }>(`SELECT value FROM settings WHERE key = 'stage_workflows'`);
  const value = row?.value;
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  return Object.fromEntries(Object.entries(value).filter((e): e is [string, string] => typeof e[1] === "string"));
}

// n8n editor link for one execution (plan section 14). null when the execution ID or the stage's
// workflow is unknown. Opening it still needs the n8n login.
export function executionLink(workflows: StageWorkflows, stage: string, executionId: string | null | undefined,
  editorUrl = config().N8N_EDITOR_URL): string | null {
  const workflowId = workflows[stage];
  if (!executionId || !workflowId) return null;
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(workflowId) || !/^[0-9A-Za-z_-]{1,64}$/.test(executionId)) return null;
  return `${editorUrl.replace(/\/$/, "")}/workflow/${workflowId}/executions/${executionId}`;
}

export type ChannelOption = { id: number; slug: string; display_name: string; status: string };

export async function channelOptions(): Promise<ChannelOption[]> {
  return query<ChannelOption>(
    `SELECT id, slug, display_name, status::text AS status FROM channels WHERE status <> 'system' ORDER BY display_name, id`);
}
