import "server-only";

import { parseActor, type Actor } from "@/lib/actor";
import { config } from "@/server/config";
import { query, queryOne } from "@/server/db";

// Operations page read model (FR-1713). Service health: the database answers this query, n8n and the
// renderer answer their health endpoints over the internal network (GET, no data; 3 s each).

export type Probe = { name: string; ok: boolean; detail: string };

async function probe(name: string, url: string): Promise<Probe> {
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(3000), cache: "no-store" });
    return { name, ok: res.ok, detail: res.ok ? "answering" : `answered ${res.status}` };
  } catch {
    return { name, ok: false, detail: "not reachable" };
  }
}

export type OpsState = {
  scheduler_enabled: boolean; disk_space_low: boolean; backup_requested_at: string | null;
  last_backup_at: Date | null; last_backup_failed_at: Date | null; expired_leases: number; held_leases: number;
  stopped_videos: number; awaiting_review: number; now: Date;
};
export type OperatorAction = { id: number; occurred_at: Date; message: string; action: string | null; actor: Actor | null };

export async function operations() {
  const cfg = config();
  const [state, actions, n8n, renderer] = await Promise.all([
    queryOne<OpsState>(
      `SELECT coalesce((setting('scheduler_enabled') #>> '{}')::boolean, false) AS scheduler_enabled,
              coalesce((setting('disk_space_low') #>> '{}')::boolean, false) AS disk_space_low,
              setting('backup_requested_at') #>> '{}' AS backup_requested_at,
              (SELECT max(occurred_at) FROM events WHERE type = 'backup_done') AS last_backup_at,
              (SELECT max(occurred_at) FROM events WHERE type = 'backup_failed') AS last_backup_failed_at,
              (SELECT count(*) FROM videos WHERE lease_expires_at < now()) AS expired_leases,
              (SELECT count(*) FROM videos WHERE lease_expires_at >= now()) AS held_leases,
              (SELECT count(*) FROM videos WHERE status IN ('failed', 'quality_failed', 'budget_blocked')) AS stopped_videos,
              (SELECT count(*) FROM videos WHERE status = 'ready_for_review') AS awaiting_review,
              now() AS now`).catch(() => null),
    query<Omit<OperatorAction, "actor"> & { actor: unknown }>(
      `SELECT id, occurred_at, message, data ->> 'action' AS action, data -> 'actor' AS actor FROM events
        WHERE type = 'operator_action' ORDER BY occurred_at DESC, id DESC LIMIT 10`)
      .then((rows) => rows.map((r) => ({ ...r, actor: parseActor(r.actor) }))).catch(() => []),
    probe("n8n", `${cfg.N8N_INTERNAL_URL.replace(/\/$/, "")}/healthz/readiness`),
    probe("Renderer", cfg.RENDERER_HEALTH_URL),
  ]);
  const db: Probe = { name: "Database", ok: state !== null, detail: state ? "answering" : "not reachable" };
  let backup: Probe;
  if (!state) backup = { name: "Backups", ok: false, detail: "unknown (database not reachable)" };
  else if (state.last_backup_failed_at && (!state.last_backup_at || state.last_backup_failed_at > state.last_backup_at))
    backup = { name: "Backups", ok: false, detail: "the last backup failed" };
  else if (!state.last_backup_at) backup = { name: "Backups", ok: false, detail: "no backup recorded yet" };
  else {
    const hours = (state.now.getTime() - state.last_backup_at.getTime()) / 3_600_000;
    backup = { name: "Backups", ok: hours <= 26, detail: hours <= 26 ? "recent" : `newest is ${Math.round(hours)} hours old` };
  }
  return { state, actions, probes: [db, n8n, renderer, backup] };
}
