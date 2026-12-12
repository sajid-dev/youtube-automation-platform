import "server-only";

import { Pool, types, type QueryResultRow } from "pg";

import { setDisplayTimeZone } from "@/lib/format";
import { config } from "@/server/config";

// Read path (constitution XII): the read-only role from DATABASE_URL, read-only transactions by
// default, 5-second statement timeout. The web application never writes; changes go through n8n.
// Numeric money values and bigint counts are small enough to be JavaScript numbers.
types.setTypeParser(types.builtins.NUMERIC, (v) => Number(v));
types.setTypeParser(types.builtins.INT8, (v) => Number(v));
// Calendar dates (production day, budget day) stay "YYYY-MM-DD": a Date would put them at midnight UTC.
types.setTypeParser(types.builtins.DATE, (v) => v);

let pool: Pool | undefined;

function getPool(): Pool {
  if (!pool) {
    pool = new Pool({
      connectionString: config().DATABASE_URL,
      max: 5,
      idleTimeoutMillis: 30_000,
      connectionTimeoutMillis: 5_000,
      statement_timeout: 5_000,
      application_name: "ytauto-web",
      options: "-c default_transaction_read_only=on",
    });
    // An idle client's connection dropped (e.g. postgres restarted); the pool replaces it.
    pool.on("error", (err) => console.error(JSON.stringify({ level: "error", event: "db_pool_error", code: (err as { code?: string }).code ?? null })));
  }
  return pool;
}

// The one time zone (2026-12-06) is settings.timezone, set on the Settings page; the container runs in
// UTC. Pages show times in it: it is re-read at most every 30 seconds, before a page's queries return.
let zoneCheckedAt = 0;
async function refreshTimeZone(): Promise<void> {
  if (Date.now() - zoneCheckedAt < 30_000) return;
  zoneCheckedAt = Date.now();
  try {
    const r = await getPool().query<{ tz: string | null }>(`SELECT setting('timezone') #>> '{}' AS tz`);
    setDisplayTimeZone(r.rows[0]?.tz ?? null);
  } catch {
    zoneCheckedAt = 0; // try again with the next query
  }
}

// Parameterized queries only: pass values in `params`, never inside `text`.
export async function query<T extends QueryResultRow>(text: string, params: readonly unknown[] = []): Promise<T[]> {
  await refreshTimeZone();
  const result = await getPool().query<T>(text, params as unknown[]);
  return result.rows;
}

export async function queryOne<T extends QueryResultRow>(text: string, params: readonly unknown[] = []): Promise<T | null> {
  return (await query<T>(text, params))[0] ?? null;
}
