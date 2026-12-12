import "server-only";

import { query, queryOne } from "@/server/db";

// Niche and channel-link review read model (T046, contracts/web-app.md /niches, /review). Reads existing
// records only; decisions go through POST /api/decisions -> n8n ui-review-decision, which applies the
// same "pending" rules as below (a niche is pending while recommended; a link while the channel has a
// niche and no standing approval for that niche).

export const NICHE_STATUSES = ["recommended", "approved", "rejected", "retired"] as const;
export const SCORE_KEYS = ["demand", "competition", "opportunity", "feasibility", "monetization"] as const;

export type Score = { score: number; rationale: string };
export type Pillar = { key: string; name: string; description?: string };

export type NicheRow = {
  id: number; name: string; status: string; overall_score: number; scores: Record<string, Score>;
  risk_flags: string[]; discovery_run_key: string; evidence_count: number; channel_count: number;
  /** FR-209: names suggested by discovery, the chosen one and its slug (null until chosen). */
  channel_name_suggestions: string[]; channel_name: string | null; channel_slug: string | null;
  /** The latest request for more AI channel names (FR-209), or null. */
  name_request: NameRequest | null;
  /** The niche's channel, once registered. */
  channel: { id: number; display_name: string; slug: string; status: string } | null;
  /** FR-210: the channel's YouTube adapter workflow in n8n, once created from the niche page, and the
   * YouTube sign-in credential it uses (kept across a forced rename). */
  adapter: { workflow_id: string; slug: string; credential_id: string | null; credential_name: string | null; created_at: string | null } | null;
  created_at: Date; updated_at: Date;
  /** Spec 027: the evaluation's advice and verdict (null for older niches) and the image under /work. */
  advice: string | null; ai_recommends: boolean | null; image_path: string | null;
};

export type NameRequest = {
  state: "running" | "done" | "failed"; at: string; added: string[] | null; error: string | null;
};

export type ImageRequest = { state: "running" | "done" | "failed"; error: string | null };

export type ResearchRequest = {
  state: "running" | "done" | "rejected" | "failed"; niche: string; at: Date; error: string | null; niche_id: number | null;
};

export type NicheDetail = NicheRow & {
  /** The latest request for the niche's image, or null. */
  image_request: ImageRequest | null;
  content_pillars: Pillar[]; example_topics: string[]; approved_at: Date | null;
  decision: { decision: string; reviewer: string; decided_by: string | null; decided_by_name: string | null; reason: string | null;
    decided_at: Date } | null;
};

export type Evidence = {
  id: number; url: string; title: string | null; source_type: string; metrics: Record<string, unknown>; retrieved_at: Date;
};

export type PendingLink = {
  channel_id: number; channel_name: string; channel_status: string; niche_id: number; niche_name: string;
  niche_status: string; created_at: Date;
};

export type ReviewVideo = {
  id: number; channel_name: string; production_date: string; format: string; title: string | null; updated_at: Date;
};

const NICHE_COLUMNS = `
  n.id, n.name, n.status::text AS status, n.overall_score, n.scores, n.risk_flags, n.discovery_run_key,
  (SELECT count(*) FROM niche_evidence e WHERE e.niche_id = n.id) AS evidence_count,
  (SELECT count(*) FROM channels c WHERE c.niche_id = n.id AND c.status <> 'system') AS channel_count,
  n.channel_name_suggestions, n.channel_name, nullif(channel_slug(n.channel_name), '') AS channel_slug,
  (SELECT jsonb_build_object('id', c.id, 'display_name', c.display_name, 'slug', c.slug, 'status', c.status)
     FROM channels c WHERE c.niche_id = n.id AND c.status <> 'system') AS channel,
  CASE WHEN n.adapter_workflow_id IS NOT NULL THEN jsonb_build_object('workflow_id', n.adapter_workflow_id,
         'slug', n.adapter_workflow_slug, 'credential_id', n.adapter_credential_id, 'credential_name', n.adapter_credential_name,
         'created_at', n.adapter_created_at) END AS adapter,
  (SELECT jsonb_build_object(
            'state', CASE e.type WHEN 'niche_channel_names_suggested' THEN 'done' WHEN 'niche_channel_names_failed' THEN 'failed'
                     ELSE CASE WHEN e.created_at > now() - interval '10 minutes' THEN 'running' ELSE 'failed' END END,
            'at', e.occurred_at, 'added', e.data -> 'added',
            'error', CASE WHEN e.type = 'niche_channel_names_started' THEN 'no answer within 10 minutes'
                          ELSE e.data #>> '{error,message}' END)
     FROM events e
    WHERE e.type IN ('niche_channel_names_started', 'niche_channel_names_suggested', 'niche_channel_names_failed')
      AND e.data ->> 'niche_id' = n.id::text
    ORDER BY e.id DESC LIMIT 1) AS name_request,
  n.advice, n.ai_recommends, n.image_path,
  n.created_at, n.updated_at`;

export const NICHE_PAGE_SIZE = 50;

export async function listNiches(status?: string, page = 1): Promise<{ rows: NicheRow[]; total: number }> {
  const [rows, count] = await Promise.all([
    query<NicheRow>(
      `SELECT ${NICHE_COLUMNS} FROM niches n
        WHERE ($1::text IS NULL OR n.status::text = $1)
        ORDER BY (n.status = 'recommended') DESC, n.overall_score DESC, n.id DESC
        LIMIT $2 OFFSET $3`, [status ?? null, NICHE_PAGE_SIZE, (page - 1) * NICHE_PAGE_SIZE]),
    queryOne<{ total: number }>(`SELECT count(*) AS total FROM niches n WHERE ($1::text IS NULL OR n.status::text = $1)`, [status ?? null]),
  ]);
  return { rows, total: count!.total };
}

export async function nicheDetail(id: number) {
  const niche = await queryOne<NicheDetail>(
    `SELECT ${NICHE_COLUMNS}, n.content_pillars, n.example_topics, n.approved_at,
            (SELECT jsonb_build_object(
                      'state', CASE e.type WHEN 'niche_image_created' THEN 'done' WHEN 'niche_image_failed' THEN 'failed'
                               ELSE CASE WHEN e.created_at > now() - interval '10 minutes' THEN 'running' ELSE 'failed' END END,
                      'error', CASE WHEN e.type = 'niche_image_started' THEN 'no answer within 10 minutes'
                                    ELSE e.data #>> '{error,message}' END)
               FROM events e
              WHERE e.type IN ('niche_image_started', 'niche_image_created', 'niche_image_failed')
                AND e.data ->> 'niche_id' = n.id::text
              ORDER BY e.id DESC LIMIT 1) AS image_request,
            (SELECT jsonb_build_object('decision', a.decision, 'reviewer', a.reviewer, 'decided_by', a.decided_by,
                                       'decided_by_name', a.decided_by_name, 'reason', a.reason,
                                       'decided_at', a.decided_at)
               FROM approvals a WHERE a.subject_type = 'niche' AND a.niche_id = n.id AND NOT a.is_void
              ORDER BY a.decided_at DESC, a.id DESC LIMIT 1) AS decision
       FROM niches n WHERE n.id = $1::bigint`, [id]);
  if (!niche) return null;
  const [evidence, links] = await Promise.all([
    query<Evidence>(
      `SELECT id, url, title, source_type, metrics, retrieved_at FROM niche_evidence
        WHERE niche_id = $1::bigint ORDER BY source_type, id`, [id]),
    pendingLinks(id),
  ]);
  return { niche, evidence, links };
}

// The latest research of a typed niche (spec 027), read from its events: there is no row until it succeeds.
export async function latestResearch(): Promise<ResearchRequest | null> {
  return queryOne<ResearchRequest>(
    `SELECT s.data ->> 'niche' AS niche, s.occurred_at AS at,
            CASE WHEN f.type = 'niche_discovery_failed' THEN 'failed'
                 WHEN f.type = 'niche_discovery_completed' THEN CASE WHEN d.reason IS NULL THEN 'done' ELSE 'rejected' END
                 WHEN s.created_at > now() - interval '60 minutes' THEN 'running' ELSE 'failed' END AS state,
            coalesce(d.reason, f.data #>> '{error,message}',
                     CASE WHEN f.id IS NULL AND s.created_at <= now() - interval '60 minutes' THEN 'no answer within 60 minutes' END) AS error,
            (SELECT n.id FROM niches n WHERE lower(n.name) = lower(s.data ->> 'niche') LIMIT 1) AS niche_id
       FROM events s
       LEFT JOIN LATERAL (SELECT id, type, data FROM events e
                           WHERE e.type IN ('niche_discovery_completed', 'niche_discovery_failed')
                             AND e.data ->> 'run_key' = s.data ->> 'run_key'
                           ORDER BY e.id DESC LIMIT 1) f ON true
       LEFT JOIN LATERAL (SELECT x ->> 'reason' AS reason FROM jsonb_array_elements(coalesce(f.data -> 'dropped', '[]')) x
                           WHERE x ->> 'name' = s.data ->> 'niche' LIMIT 1) d ON true
      WHERE s.type = 'niche_discovery_started' AND s.data ? 'niche'
      ORDER BY s.id DESC LIMIT 1`);
}

// Links waiting for a decision; nicheId narrows them to one niche.
export async function pendingLinks(nicheId?: number): Promise<PendingLink[]> {
  return query<PendingLink>(
    `SELECT c.id AS channel_id, c.display_name AS channel_name, c.status::text AS channel_status,
            n.id AS niche_id, n.name AS niche_name, n.status::text AS niche_status, c.created_at
       FROM channels c JOIN niches n ON n.id = c.niche_id
      WHERE c.status <> 'system' AND ($1::bigint IS NULL OR n.id = $1::bigint)
        AND NOT EXISTS (SELECT 1 FROM approvals a WHERE a.subject_type = 'channel_link' AND a.niche_id = c.niche_id
                          AND a.channel_id = c.id AND NOT a.is_void)
      ORDER BY c.created_at, c.id`, [nicheId ?? null]);
}

export async function reviewQueue() {
  const [{ rows: niches, total: nicheTotal }, links, videos, videoCount] = await Promise.all([
    listNiches("recommended"),
    pendingLinks(),
    query<ReviewVideo>(
      `SELECT v.id, c.display_name AS channel_name, to_char(v.production_date, 'YYYY-MM-DD') AS production_date,
              v.format::text AS format, t.title, v.updated_at
         FROM videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id
        WHERE v.status = 'ready_for_review'
        ORDER BY v.updated_at, v.id LIMIT 100`),
    queryOne<{ total: number }>(`SELECT count(*) AS total FROM videos WHERE status = 'ready_for_review'`),
  ]);
  // The queue shows the first 50 niches and 100 videos; the totals say how many wait in all.
  return { niches, nicheTotal, links, videos, videoTotal: videoCount!.total };
}

// Evidence links: only http(s) URLs become links (the column is checked, this is a second gate).
export function safeUrl(url: string): string | null {
  return /^https?:\/\/[^\s"<>]+$/i.test(url) ? url : null;
}

export function scoreList(scores: Record<string, Score> | null | undefined): { key: string; score: number | null; rationale: string }[] {
  return SCORE_KEYS.map((key) => {
    const s = scores?.[key];
    return { key, score: typeof s?.score === "number" ? s.score : null, rationale: typeof s?.rationale === "string" ? s.rationale : "" };
  });
}
