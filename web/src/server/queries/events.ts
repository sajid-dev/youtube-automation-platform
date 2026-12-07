import "server-only";

import { query, queryOne } from "@/server/db";

// Event log (FR-1716): filters are parameters, never SQL text.
export const EVENT_LEVELS = ["info", "warning", "error"] as const;
export const PAGE_SIZE = 50;

// start / end: only events from start (included) to end (excluded); none for any time.
export type EventFilters = { type?: string; level?: string; channelId?: number; q?: string; start?: Date; end?: Date; page: number };
export type LogRow = {
  id: number; occurred_at: Date; level: string; type: string; channel_slug: string; video_id: number | null;
  stage: string | null; message: string;
};

const EVENT_WHERE = `
      WHERE ($1::text IS NULL OR e.type = $1) AND ($2::text IS NULL OR e.level::text = $2)
        AND ($3::bigint IS NULL OR e.channel_id = $3) AND ($4::text IS NULL OR e.message ILIKE '%' || $4 || '%')
        AND ($5::timestamptz IS NULL OR e.occurred_at >= $5) AND ($6::timestamptz IS NULL OR e.occurred_at < $6)`;

export async function listEvents(f: EventFilters) {
  const params = [f.type ?? null, f.level ?? null, f.channelId ?? null, f.q ?? null, f.start ?? null, f.end ?? null];
  const [rows, count] = await Promise.all([
    query<LogRow>(
      `SELECT e.id, e.occurred_at, e.level::text AS level, e.type, c.slug AS channel_slug, e.video_id, e.stage::text AS stage, e.message
         FROM events e JOIN channels c ON c.id = e.channel_id ${EVENT_WHERE}
        ORDER BY e.occurred_at DESC, e.id DESC LIMIT $7 OFFSET $8`, [...params, PAGE_SIZE, (f.page - 1) * PAGE_SIZE]),
    queryOne<{ total: number }>(`SELECT count(*) AS total FROM events e JOIN channels c ON c.id = e.channel_id ${EVENT_WHERE}`, params),
  ]);
  return { rows, total: count!.total };
}

export async function eventTypes(): Promise<string[]> {
  return (await query<{ type: string }>(`SELECT DISTINCT type FROM events ORDER BY 1`)).map((r) => r.type);
}
