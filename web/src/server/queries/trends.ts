import "server-only";

import { bucketRange, type Row } from "@/lib/charts";
import type { Period } from "@/lib/period";
import { query, queryOne } from "@/server/db";
import { bucketSql } from "@/server/queries/period";

// Trends read model (FR-1714, AC-1707): aggregated from the stored records on every request, nothing
// kept. A period is a preset (whole budget days) or a date and time range in the production timezone;
// costs count by when they were reserved, events, decisions and publications by when they happened.
// The charts add up hours, days, weeks (Monday first) or months, by the period's length.

export type ChannelRow = { id: number; slug: string; status: string; channel: string; spend: number; produced: number; failed: number; approved: number; rejected: number };

export async function trends(period: Period, by: "provider" | "channel") {
  const { start, end, grain, from, to } = period;
  const [spend, output, { channels, totals }] = await Promise.all([
    query<Row>(
      `SELECT ${bucketSql("ce.created_at", grain)} AS day,
              ${by === "provider" ? "ce.provider" : "c.display_name"} AS key,
              sum(coalesce(ce.actual_usd, ce.estimated_usd)) AS value
         FROM cost_entries ce JOIN channels c ON c.id = ce.channel_id
        WHERE ce.created_at >= $1 AND ce.created_at < $2 AND ce.status <> 'released'
        GROUP BY 1, 2`, [start, end]),
    query<Row>(
      `SELECT ${bucketSql("occurred_at", grain)} AS day,
              CASE WHEN type = 'video_ready_for_review' THEN 'Reached review' ELSE 'Failed' END AS key, count(*) AS value
         FROM events
        WHERE type IN ('video_ready_for_review', 'video_failed', 'video_quality_failed')
          AND occurred_at >= $1 AND occurred_at < $2
        GROUP BY 1, 2`, [start, end]),
    periodSummary(period),
  ]);
  return { days: bucketRange(from, to, grain), spend, output, channels, totals };
}

/** Per channel and in all, over the period: spend, videos that reached review or failed, review
 * decisions, and publications. Shared by Trends and the Overview's period totals. */
export async function periodSummary(period: Period) {
  const params = [period.start, period.end];
  const [channels, totals] = await Promise.all([
    query<ChannelRow>(
      `SELECT c.id, c.slug, c.status::text AS status, c.display_name AS channel,
              coalesce((SELECT sum(coalesce(ce.actual_usd, ce.estimated_usd)) FROM cost_entries ce
                         WHERE ce.channel_id = c.id AND ce.status <> 'released' AND ce.created_at >= $1 AND ce.created_at < $2), 0) AS spend,
              (SELECT count(*) FROM events e WHERE e.channel_id = c.id AND e.type = 'video_ready_for_review'
                  AND e.occurred_at >= $1 AND e.occurred_at < $2) AS produced,
              (SELECT count(*) FROM events e WHERE e.channel_id = c.id AND e.type IN ('video_failed', 'video_quality_failed')
                  AND e.occurred_at >= $1 AND e.occurred_at < $2) AS failed,
              (SELECT count(*) FROM approvals a WHERE a.channel_id = c.id AND a.subject_type = 'video' AND NOT a.is_void
                  AND a.decision <> 'reject' AND a.decided_at >= $1 AND a.decided_at < $2) AS approved,
              (SELECT count(*) FROM approvals a WHERE a.channel_id = c.id AND a.subject_type = 'video' AND NOT a.is_void
                  AND a.decision = 'reject' AND a.decided_at >= $1 AND a.decided_at < $2) AS rejected
         FROM channels c WHERE c.status <> 'system' ORDER BY spend DESC, c.display_name`, params),
    queryOne<{ spend: number; published: number }>(
      `SELECT coalesce((SELECT sum(coalesce(actual_usd, estimated_usd)) FROM cost_entries
                         WHERE created_at >= $1 AND created_at < $2 AND status <> 'released'), 0) AS spend,
              (SELECT count(*) FROM publications WHERE published_at >= $1 AND published_at < $2) AS published`, params),
  ]);
  return { channels, totals: totals! };
}
