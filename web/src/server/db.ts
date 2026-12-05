import "server-only";

import { Pool, types, type QueryResultRow } from "pg";

import { config } from "@/server/config";

// Read path (constitution XII): the read-only role from DATABASE_URL, read-only transactions by
// default, 5-second statement timeout. The web application never writes; changes go through n8n.
// Numeric money values and bigint counts are small enough to be JavaScript numbers.
types.setTypeParser(types.builtins.NUMERIC, (v) => Number(v));
types.setTypeParser(types.builtins.INT8, (v) => Number(v));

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

// Parameterized queries only: pass values in `params`, never inside `text`.
export async function query<T extends QueryResultRow>(text: string, params: readonly unknown[] = []): Promise<T[]> {
  const result = await getPool().query<T>(text, params as unknown[]);
  return result.rows;
}

export async function queryOne<T extends QueryResultRow>(text: string, params: readonly unknown[] = []): Promise<T | null> {
  return (await query<T>(text, params))[0] ?? null;
}
