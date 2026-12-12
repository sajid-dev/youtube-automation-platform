import "server-only";

import type { BudgetPeriod } from "@/lib/format";
import { query, queryOne } from "@/server/db";
import { ATTENTION_STATUSES, statusSummary } from "@/server/queries/status";

// Production overview (FR-1702): the day at a glance. Budget numbers come from the existing
// budget_status() function, the same one n8n uses to enforce caps.

export type DayBudget = {
  budget_date: string; daily_cap_usd: number; day_spent_usd: number; day_reserved_usd: number; day_remaining_usd: number;
};
export type ChannelSpend = {
  id: number; slug: string; display_name: string; status: string; channel_allocation_usd: number | null;
  channel_budget_period: BudgetPeriod; channel_charged_today_usd: number | null; channel_charged_usd: number | null;
  channel_remaining_usd: number | null;
};
export type EventSummary = {
  id: number; occurred_at: Date; level: string; type: string; channel_slug: string | null; video_id: number | null;
  stage: string | null; message: string | null;
};

export type RecentPublication = {
  video_id: number; channel_slug: string; title: string | null; status: string; youtube_url: string | null;
  publish_at: Date | null; published_at: Date | null;
};

export class TimezoneMissing extends Error {}

export async function productionDay(): Promise<string> {
  try {
    const row = await queryOne<{ day: string }>(`SELECT to_char(budget_today(), 'YYYY-MM-DD') AS day`);
    return row!.day;
  } catch (err) {
    if (String((err as Error).message).includes("timezone_missing")) throw new TimezoneMissing();
    throw err;
  }
}

export async function overview() {
  const day = await productionDay();
  const [summary, budget, channels, counts, events, publications] = await Promise.all([
    statusSummary(day),
    queryOne<{ s: DayBudget }>(`SELECT budget_status(NULL, NULL) AS s`),
    query<ChannelSpend>(
      `SELECT c.id, c.slug, c.display_name, c.status::text AS status,
              (b.s ->> 'channel_allocation_usd')::numeric AS channel_allocation_usd,
              b.s ->> 'channel_budget_period' AS channel_budget_period,
              (b.s ->> 'channel_charged_today_usd')::numeric AS channel_charged_today_usd,
              (b.s ->> 'channel_charged_usd')::numeric AS channel_charged_usd,
              (b.s ->> 'channel_remaining_usd')::numeric AS channel_remaining_usd
         FROM channels c CROSS JOIN LATERAL (SELECT budget_status(c.id, NULL) AS s) b
        WHERE c.status IN ('active', 'paused', 'auth_failed')
        ORDER BY c.display_name, c.id`),
    queryOne<{ awaiting_review: number; needs_attention: number; pending_niches: number; pending_links: number }>(
      `SELECT (SELECT count(*) FROM videos WHERE status = 'ready_for_review') AS awaiting_review,
              (SELECT count(*) FROM videos WHERE status::text = ANY($1::text[])) AS needs_attention,
              (SELECT count(*) FROM niches WHERE status = 'recommended') AS pending_niches,
              (SELECT count(*) FROM channels c WHERE c.status = 'onboarding' AND c.niche_id IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM approvals a WHERE a.subject_type = 'channel_link'
                                  AND a.channel_id = c.id AND NOT a.is_void)) AS pending_links`,
      [[...ATTENTION_STATUSES]]),
    query<EventSummary>(
      `SELECT e.id, e.occurred_at, e.level::text AS level, e.type,
              CASE WHEN c.status <> 'system' THEN c.slug END AS channel_slug, e.video_id,
              e.stage::text AS stage, e.message
         FROM events e LEFT JOIN channels c ON c.id = e.channel_id
        ORDER BY e.occurred_at DESC, e.id DESC LIMIT 10`),
    query<RecentPublication>(
      `SELECT p.video_id, c.slug AS channel_slug, coalesce(v.title, t.title) AS title, p.status::text AS status,
              p.youtube_url, p.publish_at, p.published_at
         FROM publications p JOIN videos v ON v.id = p.video_id JOIN channels c ON c.id = p.channel_id
         LEFT JOIN topics t ON t.id = v.topic_id
        ORDER BY p.updated_at DESC, p.video_id DESC LIMIT 10`),
  ]);
  const paused = await queryOne<{ paused: boolean }>(
    `SELECT NOT coalesce((setting('scheduler_enabled') #>> '{}')::boolean, false) AS paused`);
  return { day, summary, budget: budget!.s, channels, counts: counts!, events, publications, paused: paused?.paused ?? false };
}
