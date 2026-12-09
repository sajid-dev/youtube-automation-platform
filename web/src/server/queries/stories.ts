import "server-only";

import { query, queryOne } from "@/server/db";

// Stories (FR-1722-FR-1726): a video up to its storyboard. Read only; the buttons go through POST /api/stories.

export type StoryChannel = { id: number; slug: string; display_name: string; status: string; ready: boolean; allowed_formats: string[] };
export type StoryRow = {
  id: number; channel_id: number; channel_name: string; format: string; status: string; current_stage: string | null;
  title: string | null; summary: string | null; spent_usd: number; story_approved_at: Date | null;
  skip_reason: string | null; failure_reason: string | null; updated_at: Date;
};

const ROW = `v.id, v.channel_id, c.display_name AS channel_name, v.format::text AS format, v.status::text AS status,
  v.current_stage::text AS current_stage, coalesce(v.title, t.title) AS title, t.summary, v.spent_usd, v.story_approved_at,
  v.skip_reason, v.failure_reason, v.updated_at`;
const FROM = `FROM videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id`;

export async function storyChannels(): Promise<StoryChannel[]> {
  return query<StoryChannel>(
    `SELECT id, slug, display_name, status::text AS status, (status = 'active' AND last_auth_ok IS TRUE) AS ready,
            allowed_formats::text[] AS allowed_formats
       FROM channels WHERE status <> 'system' ORDER BY display_name, id`);
}

/** Stories waiting, being written or stopped, then the latest decided ones. */
export async function listStories(channelId?: number): Promise<StoryRow[]> {
  return query<StoryRow>(
    `SELECT ${ROW} ${FROM}
      WHERE ($1::bigint IS NULL OR v.channel_id = $1::bigint)
        AND (v.status = 'story_review'
             OR (v.status IN ('planned', 'producing', 'failed', 'budget_blocked') AND coalesce(v.current_stage, 'topic_select') <= 'storyboard')
             OR (v.status IN ('abandoned', 'skipped') AND coalesce(v.current_stage, 'topic_select') <= 'storyboard')
             OR v.story_approved_at IS NOT NULL OR v.skip_reason LIKE 'Story rejected:%')
      ORDER BY (v.status = 'story_review') DESC, v.updated_at DESC, v.id DESC LIMIT 100`, [channelId ?? null]);
}

export type StoryDetail = {
  story: StoryRow & { pillar_key: string | null; selection_score: number | null };
  runs: { id: number; stage: string; status: string; attempt: number; error_code: string | null; error_message: string | null }[];
  notes: string | null;
  check: { passed: boolean; scores: Record<string, number> | null; issues: { kind: string; detail: string }[] } | null;
};

export async function storyDetail(videoId: number): Promise<StoryDetail | null> {
  const story = await queryOne<StoryDetail["story"]>(`SELECT ${ROW}, t.pillar_key, t.selection_score ${FROM} WHERE v.id = $1`, [videoId]);
  if (!story) return null;
  const [runs, research, check] = await Promise.all([
    query<StoryDetail["runs"][number]>(
      `SELECT id, stage::text AS stage, status::text AS status, attempt, error_code, error_message
         FROM stage_runs WHERE video_id = $1 AND stage <= 'storyboard' ORDER BY id`, [videoId]),
    queryOne<{ notes: string | null }>(
      `SELECT outputs ->> 'notes' AS notes FROM stage_runs
        WHERE video_id = $1 AND stage = 'research' AND outputs ? 'notes' ORDER BY id DESC LIMIT 1`, [videoId]),
    queryOne<{ passed: boolean | null; scores: Record<string, number> | null; issues: { kind: string; detail: string }[] | null }>(
      `SELECT (outputs ->> 'passed')::boolean AS passed, outputs -> 'scores' AS scores, outputs -> 'issues' AS issues
         FROM stage_runs WHERE video_id = $1 AND stage = 'script_check' AND outputs ? 'passed' ORDER BY id DESC LIMIT 1`, [videoId]),
  ]);
  return { story, runs, notes: research?.notes ?? null,
    check: check ? { passed: check.passed === true, scores: check.scores, issues: check.issues ?? [] } : null };
}
