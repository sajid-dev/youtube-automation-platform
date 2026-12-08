import "server-only";

import { parseActor, type Actor } from "@/lib/actor";
import { query, queryOne } from "@/server/db";

// Production history of one video (FR-1607, AC-1704): everything comes from the application tables,
// which are the permanent record (n8n execution data is pruned after 14 days).

export type VideoDetail = {
  id: number; channel_id: number; channel_slug: string; channel_name: string; production_date: string;
  slot_number: number; sequence_no: number | null; format: string; status: string; current_stage: string | null;
  title: string | null; topic_id: number | null; topic_title: string | null; failure_reason: string | null;
  skip_reason: string | null; spent_usd: number; estimated_cost_usd: number | null; drive_folder_id: string | null;
  lease_owner: string | null; lease_expires_at: Date | null; next_attempt_at: Date | null; created_at: Date; updated_at: Date;
};
export type StageRun = {
  id: number; stage: string; attempt: number; status: string; n8n_execution_id: string | null;
  started_at: Date | null; finished_at: Date | null; error_code: string | null; error_message: string | null;
  retryable: boolean | null; cost_usd: number;
};
export type EventRow = {
  id: number; occurred_at: Date; level: string; type: string; stage: string | null; n8n_execution_id: string | null;
  message: string | null; actor: Actor | null;
};
export type CostEntry = {
  id: number; budget_date: string; stage_run_id: number | null; capability: string; provider: string; model: string;
  attempt: number | null; status: string; estimated_usd: number | null; actual_usd: number | null; settled_at: Date | null;
};
export type ApprovalRow = {
  id: number; decision: string; reviewer: string | null; decided_by: string | null; decided_by_name: string | null;
  reason: string | null; publish_at: Date | null;
  contains_synthetic_media: boolean | null; is_void: boolean; decided_at: Date | null;
};
export type PublicationRow = {
  status: string; youtube_video_id: string | null; youtube_url: string | null; privacy: string | null;
  publish_at: Date | null; processed_at: Date | null; published_at: Date | null; last_error: string | null; attempts: number;
};

export async function videoHistory(videoId: number) {
  const video = await queryOne<VideoDetail>(
    `SELECT v.id, v.channel_id, c.slug AS channel_slug, c.display_name AS channel_name,
            to_char(v.production_date, 'YYYY-MM-DD') AS production_date, v.slot_number, v.sequence_no,
            v.format::text AS format, v.status::text AS status, v.current_stage::text AS current_stage,
            coalesce(v.title, t.title) AS title, v.topic_id, t.title AS topic_title, v.failure_reason, v.skip_reason,
            v.spent_usd, v.estimated_cost_usd, v.drive_folder_id, v.lease_owner, v.lease_expires_at,
            v.next_attempt_at, v.created_at, v.updated_at
       FROM videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id
      WHERE v.id = $1`, [videoId]);
  if (!video) return null;

  const [stageRuns, events, costEntries, approvals, publication, counts] = await Promise.all([
    query<StageRun>(
      `SELECT sr.id, sr.stage::text AS stage, sr.attempt, sr.status::text AS status, sr.n8n_execution_id,
              sr.started_at, sr.finished_at, sr.error_code, sr.error_message, sr.retryable,
              coalesce((SELECT sum(coalesce(ce.actual_usd, ce.estimated_usd)) FROM cost_entries ce
                         WHERE ce.stage_run_id = sr.id AND ce.status <> 'released'), 0) AS cost_usd
         FROM stage_runs sr WHERE sr.video_id = $1
        ORDER BY array_position(enum_range(NULL::stage_name), sr.stage), sr.attempt, sr.id`, [videoId]),
    query<Omit<EventRow, "actor"> & { actor: unknown }>(
      `SELECT id, occurred_at, level::text AS level, type, stage::text AS stage, n8n_execution_id, message, data -> 'actor' AS actor
         FROM events WHERE video_id = $1 ORDER BY occurred_at DESC, id DESC LIMIT 500`, [videoId])
      .then((rows) => rows.map((r) => ({ ...r, actor: parseActor(r.actor) }))),
    query<CostEntry>(
      `SELECT id, to_char(budget_date, 'YYYY-MM-DD') AS budget_date, stage_run_id, capability, provider, model,
              attempt, status::text AS status, estimated_usd, actual_usd, settled_at
         FROM cost_entries WHERE video_id = $1 ORDER BY created_at, id`, [videoId]),
    query<ApprovalRow>(
      `SELECT id, decision::text AS decision, reviewer, decided_by, decided_by_name, reason, publish_at, contains_synthetic_media, is_void, decided_at
         FROM approvals WHERE video_id = $1 AND subject_type = 'video' ORDER BY decided_at NULLS LAST, id`, [videoId]),
    queryOne<PublicationRow>(
      `SELECT status::text AS status, youtube_video_id, youtube_url, privacy, publish_at, processed_at, published_at,
              last_error, attempts
         FROM publications WHERE video_id = $1`, [videoId]),
    // Scenes and the pictures and clips made so far, for the progress of those two stages.
    queryOne<{ scenes: number; clip_scenes: number; images: number; clips: number }>(
      `SELECT (SELECT count(*) FROM scenes WHERE video_id = $1)::int AS scenes,
              (SELECT count(*) FROM scenes WHERE video_id = $1 AND visual_type = 'clip')::int AS clip_scenes,
              (SELECT count(DISTINCT scene_id) FROM assets WHERE video_id = $1 AND asset_type = 'image')::int AS images,
              (SELECT count(DISTINCT scene_id) FROM assets WHERE video_id = $1 AND asset_type = 'clip')::int AS clips`, [videoId]),
  ]);
  return { video, stageRuns, events, costEntries, approvals, publication, counts: counts ?? { scenes: 0, clip_scenes: 0, images: 0, clips: 0 } };
}

export type VideoHistory = NonNullable<Awaited<ReturnType<typeof videoHistory>>>;

// Statuses from which the Operator may retry or abandon (FR-1609; working once T098 exists).
export const RECOVERABLE_STATUSES = new Set(["failed", "quality_failed", "budget_blocked"]);
