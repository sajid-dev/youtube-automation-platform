import "server-only";

import { query } from "@/server/db";

// Event log (FR-1716): filters are parameters, never SQL text.
export const EVENT_LEVELS = ["info", "warning", "error"] as const;
export const PAGE_SIZE = 50;

export type EventFilters = { type?: string; level?: string; channelId?: number; q?: string; page: number };
export type LogRow = {
  id: number; occurred_at: Date; level: string; type: string; channel_slug: string; video_id: number | null;
  stage: string | null; message: string;
};

export async function listEvents(f: EventFilters) {
  const rows = await query<LogRow>(
    `SELECT e.id, e.occurred_at, e.level::text AS level, e.type, c.slug AS channel_slug, e.video_id, e.stage::text AS stage, e.message
       FROM events e JOIN channels c ON c.id = e.channel_id
      WHERE ($1::text IS NULL OR e.type = $1) AND ($2::text IS NULL OR e.level::text = $2)
        AND ($3::bigint IS NULL OR e.channel_id = $3) AND ($4::text IS NULL OR e.message ILIKE '%' || $4 || '%')
      ORDER BY e.occurred_at DESC, e.id DESC LIMIT $5 OFFSET $6`,
    [f.type ?? null, f.level ?? null, f.channelId ?? null, f.q ?? null, PAGE_SIZE + 1, (f.page - 1) * PAGE_SIZE]);
  return { rows: rows.slice(0, PAGE_SIZE), more: rows.length > PAGE_SIZE };
}

export async function eventTypes(): Promise<string[]> {
  return (await query<{ type: string }>(`SELECT DISTINCT type FROM events ORDER BY 1`)).map((r) => r.type);
}
