import "server-only";

import { parseActor, type Actor } from "@/lib/actor";
import { query, queryOne } from "@/server/db";

// Event log (FR-1716): filters are parameters, never SQL text.
export const EVENT_LEVELS = ["info", "warning", "error"] as const;
export const PAGE_SIZE = 50;

// start / end: only events from start (included) to end (excluded); none for any time.
// actor: only changes made from the web application by this username (FR-1720).
export type EventFilters = { type?: string; level?: string; channelId?: number; q?: string; start?: Date; end?: Date;
  actor?: string; page: number };
export type LogRow = {
  id: number; occurred_at: Date; level: string; type: string; channel_slug: string; video_id: number | null;
  stage: string | null; message: string; actor: Actor | null;
};

const EVENT_WHERE = `
      WHERE ($1::text IS NULL OR e.type = $1) AND ($2::text IS NULL OR e.level::text = $2)
        AND ($3::bigint IS NULL OR e.channel_id = $3) AND ($4::text IS NULL OR e.message ILIKE '%' || $4 || '%')
        AND ($5::timestamptz IS NULL OR e.occurred_at >= $5) AND ($6::timestamptz IS NULL OR e.occurred_at < $6)
        AND ($7::text IS NULL OR (e.data ? 'actor' AND e.data #>> '{actor,username}' = $7))`;

export async function listEvents(f: EventFilters) {
  const params = [f.type ?? null, f.level ?? null, f.channelId ?? null, f.q ?? null, f.start ?? null, f.end ?? null, f.actor ?? null];
  const [rows, count] = await Promise.all([
    query<Omit<LogRow, "actor"> & { actor: unknown }>(
      `SELECT e.id, e.occurred_at, e.level::text AS level, e.type, c.slug AS channel_slug, e.video_id, e.stage::text AS stage, e.message,
              e.data -> 'actor' AS actor
         FROM events e JOIN channels c ON c.id = e.channel_id ${EVENT_WHERE}
        ORDER BY e.occurred_at DESC, e.id DESC LIMIT $8 OFFSET $9`, [...params, PAGE_SIZE, (f.page - 1) * PAGE_SIZE]),
    queryOne<{ total: number }>(`SELECT count(*) AS total FROM events e JOIN channels c ON c.id = e.channel_id ${EVENT_WHERE}`, params),
  ]);
  return { rows: rows.map((r) => ({ ...r, actor: parseActor(r.actor) })), total: count!.total };
}

/** The web accounts that made changes, for the Events filter: username and the newest display name. */
export async function eventActors(): Promise<{ username: string; display_name: string }[]> {
  return query<{ username: string; display_name: string }>(
    `SELECT DISTINCT ON (data #>> '{actor,username}') data #>> '{actor,username}' AS username,
            coalesce(data #>> '{actor,display_name}', data #>> '{actor,username}') AS display_name
       FROM events WHERE data ? 'actor'
      ORDER BY data #>> '{actor,username}', occurred_at DESC`);
}

export async function eventTypes(): Promise<string[]> {
  return (await query<{ type: string }>(`SELECT DISTINCT type FROM events ORDER BY 1`)).map((r) => r.type);
}
