import "server-only";

import { dayRange, type Range, type Row } from "@/lib/charts";
import { query, queryOne } from "@/server/db";

// Trends read model (FR-1714, AC-1707): aggregated from the stored records on every request, nothing
// kept. Days are budget days for costs and the production timezone's dates for events.

export type ChannelRow = { channel: string; spend: number; produced: number; failed: number; approved: number; rejected: number };

export async function trends(days: Range, by: "provider" | "channel") {
  const range = await queryOne<{ from: string; to: string }>(
    `SELECT to_char(budget_today() - ($1::int - 1), 'YYYY-MM-DD') AS from, to_char(budget_today(), 'YYYY-MM-DD') AS to`, [days]);
  const { from, to } = range!;
  const tz = `coalesce(setting('timezone') #>> '{}', 'UTC')`;
  const [spend, output, channels, totals] = await Promise.all([
    query<Row>(
      `SELECT to_char(ce.budget_date, 'YYYY-MM-DD') AS day,
              ${by === "provider" ? "ce.provider" : "c.display_name"} AS key,
              sum(coalesce(ce.actual_usd, ce.estimated_usd)) AS value
         FROM cost_entries ce JOIN channels c ON c.id = ce.channel_id
        WHERE ce.budget_date BETWEEN $1::date AND $2::date AND ce.status <> 'released'
        GROUP BY 1, 2`, [from, to]),
    query<Row>(
      `SELECT to_char((occurred_at AT TIME ZONE ${tz})::date, 'YYYY-MM-DD') AS day,
              CASE WHEN type = 'video_ready_for_review' THEN 'Reached review' ELSE 'Failed' END AS key, count(*) AS value
         FROM events
        WHERE type IN ('video_ready_for_review', 'video_failed', 'video_quality_failed')
          AND (occurred_at AT TIME ZONE ${tz})::date BETWEEN $1::date AND $2::date
        GROUP BY 1, 2`, [from, to]),
    query<ChannelRow>(
      `SELECT c.display_name AS channel,
              coalesce((SELECT sum(coalesce(ce.actual_usd, ce.estimated_usd)) FROM cost_entries ce
                         WHERE ce.channel_id = c.id AND ce.status <> 'released' AND ce.budget_date BETWEEN $1::date AND $2::date), 0) AS spend,
              (SELECT count(*) FROM events e WHERE e.channel_id = c.id AND e.type = 'video_ready_for_review'
                  AND (e.occurred_at AT TIME ZONE ${tz})::date BETWEEN $1::date AND $2::date) AS produced,
              (SELECT count(*) FROM events e WHERE e.channel_id = c.id AND e.type IN ('video_failed', 'video_quality_failed')
                  AND (e.occurred_at AT TIME ZONE ${tz})::date BETWEEN $1::date AND $2::date) AS failed,
              (SELECT count(*) FROM approvals a WHERE a.channel_id = c.id AND a.subject_type = 'video' AND NOT a.is_void
                  AND a.decision <> 'reject' AND (a.decided_at AT TIME ZONE ${tz})::date BETWEEN $1::date AND $2::date) AS approved,
              (SELECT count(*) FROM approvals a WHERE a.channel_id = c.id AND a.subject_type = 'video' AND NOT a.is_void
                  AND a.decision = 'reject' AND (a.decided_at AT TIME ZONE ${tz})::date BETWEEN $1::date AND $2::date) AS rejected
         FROM channels c WHERE c.status <> 'system' ORDER BY spend DESC, c.display_name`, [from, to]),
    queryOne<{ spend: number; published: number }>(
      `SELECT coalesce((SELECT sum(coalesce(actual_usd, estimated_usd)) FROM cost_entries
                         WHERE budget_date BETWEEN $1::date AND $2::date AND status <> 'released'), 0) AS spend,
              (SELECT count(*) FROM publications WHERE (published_at AT TIME ZONE ${tz})::date BETWEEN $1::date AND $2::date) AS published`,
      [from, to]),
  ]);
  return { from, to, days: dayRange(from, to), spend, output, channels, totals: totals! };
}
