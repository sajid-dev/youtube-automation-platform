import "server-only";

import { readFile } from "node:fs/promises";
import path from "node:path";

import { SETUP_DOCS, type SetupCheck, type SetupDocId } from "@/lib/setup-docs";
import { config } from "@/server/config";
import { query, queryOne } from "@/server/db";
import { operations, type Probe } from "@/server/queries/admin";

// Setup page read model (FR-1717): the runbooks as they are in docs/runbooks, and per runbook the
// checks the stack can see for itself. Read only, like every page; each check links to the page where
// the step is done. Steps outside the stack (Google Cloud, n8n credentials) are confirmed in the guide.

/** A runbook's Markdown, or null when the file is not there (DOCS_DIR not mounted). */
export async function readRunbook(id: SetupDocId): Promise<string | null> {
  const doc = SETUP_DOCS.find((d) => d.id === id);
  if (!doc) return null;
  try {
    // The name comes from the fixed list above, never from the request.
    return await readFile(path.join(config().DOCS_DIR, `${doc.id}.md`), "utf8");
  } catch {
    return null;
  }
}

type Facts = {
  timezone: string | null; operator_name: string | null; notify_email: string | null; web_base_url: string | null;
  daily_cap_usd: string | null; integration_modes: Record<string, string> | null;
  quotas: number; quotas_confirmed: number;
  channels: number; channels_active: number; channels_auth_failed: number; channels_unverified: number;
  oldest_auth_check_hours: number | null;
  niches_approved: number; niches_named: number; niches_waiting: number; discovery_done: Date | null;
  undelivered_24h: number; errors_24h: number;
};
type Capability = { capability: string; active: string[]; unset: string[] };
type Unpriced = { provider: string; model: string };

async function facts() {
  return Promise.all([
    queryOne<Facts>(
      `SELECT setting('timezone') #>> '{}' AS timezone, setting('operator_name') #>> '{}' AS operator_name,
              setting('notify_email') #>> '{}' AS notify_email, setting('web_base_url') #>> '{}' AS web_base_url,
              setting('daily_cap_usd') #>> '{}' AS daily_cap_usd, setting('integration_modes') AS integration_modes,
              (SELECT count(*)::int FROM provider_quotas) AS quotas,
              (SELECT count(*)::int FROM provider_quotas WHERE confirmed) AS quotas_confirmed,
              c.channels, c.channels_active, c.channels_auth_failed, c.channels_unverified, c.oldest_auth_check_hours,
              n.niches_approved, n.niches_named, n.niches_waiting,
              (SELECT max(occurred_at) FROM events WHERE type = 'niche_discovery_completed') AS discovery_done,
              (SELECT count(*)::int FROM events WHERE type = 'notification_undelivered' AND occurred_at > now() - interval '24 hours') AS undelivered_24h,
              (SELECT count(*)::int FROM events WHERE level = 'error' AND occurred_at > now() - interval '24 hours') AS errors_24h
         FROM (SELECT count(*)::int AS channels,
                      count(*) FILTER (WHERE status = 'active')::int AS channels_active,
                      count(*) FILTER (WHERE status = 'auth_failed')::int AS channels_auth_failed,
                      count(*) FILTER (WHERE last_auth_ok IS NOT TRUE)::int AS channels_unverified,
                      -- hours since the oldest sign-in check of an active or paused channel; never checked counts as very old
                      CASE WHEN bool_or(last_auth_check_at IS NULL) FILTER (WHERE status IN ('active', 'paused')) THEN 1e9::float8
                           ELSE (extract(epoch FROM now() - min(last_auth_check_at) FILTER (WHERE status IN ('active', 'paused'))) / 3600)::float8
                      END AS oldest_auth_check_hours
                 FROM channels WHERE status <> 'system') c,
              (SELECT count(*) FILTER (WHERE status = 'approved')::int AS niches_approved,
                      count(*) FILTER (WHERE status = 'approved' AND channel_name IS NOT NULL)::int AS niches_named,
                      count(*) FILTER (WHERE status = 'approved' AND channel_name IS NOT NULL
                        AND NOT EXISTS (SELECT 1 FROM channels k WHERE k.niche_id = t.id))::int AS niches_waiting
                 FROM niches t) n`).catch(() => null),
    query<Capability>(
      `SELECT capability::text AS capability,
              coalesce(array_agg(DISTINCT provider) FILTER (WHERE is_active), '{}') AS active,
              coalesce(array_agg(DISTINCT provider) FILTER (WHERE is_active AND model = 'set-at-setup'), '{}') AS unset
         FROM provider_configs GROUP BY capability`).catch(() => [] as Capability[]),
    query<Unpriced>(
      `SELECT DISTINCT p.provider, p.model FROM provider_configs p
        WHERE p.is_active AND p.provider <> 'mock'
          AND NOT EXISTS (SELECT 1 FROM provider_pricing r
                           WHERE r.provider = p.provider AND r.model = p.model AND r.effective_from <= current_date)
        ORDER BY 1, 2`).catch(() => [] as Unpriced[]),
  ]);
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function fromProbe(id: string, p: Probe | undefined, href?: string): SetupCheck {
  return { id, label: `${p?.name ?? id} answers`, state: p?.ok ? "ok" : "todo", detail: p?.detail ?? "unknown", href };
}

function capabilityCheck(caps: Capability[], capability: string, label: string, optional = false): SetupCheck {
  const c = caps.find((x) => x.capability === capability);
  const live = (c?.active ?? []).filter((p) => p !== "mock");
  const id = `provider-${capability}`;
  const href = "/settings?section=providers";
  if (c && c.unset.length > 0) return { id, label, state: "todo", detail: `${c.unset.join(", ")} is active without a model`, href };
  if (live.length > 0) return { id, label, state: "ok", detail: `${live.join(", ")} active`, href };
  if ((c?.active ?? []).includes("mock")) return { id, label, state: "warn", detail: "the mock provider is active", href };
  return { id, label, state: optional ? "warn" : "todo", detail: optional ? "none active (optional)" : "no provider active", href };
}

/** The checks of every runbook, keyed by runbook. Every probe and query is read only. */
export async function setupChecks(): Promise<Record<SetupDocId, SetupCheck[]>> {
  const [ops, [f, caps, unpriced]] = await Promise.all([operations(), facts()]);
  const probe = (name: string) => ops.probes.find((p) => p.name === name);
  const s = ops.state;
  const general = "/settings?section=general";
  const has = (v: string | null | undefined) => typeof v === "string" && v.trim() !== "";
  const setting = (id: string, label: string, v: string | null | undefined): SetupCheck =>
    ({ id, label, state: has(v) ? "ok" : "todo", detail: has(v) ? (v as string) : "not set", href: general });
  const modes = f?.integration_modes ?? {};
  const quotas: SetupCheck = !f ? { id: "quotas", label: "YouTube quotas confirmed", state: "todo", detail: "unknown", href: "/settings?section=quotas" }
    : { id: "quotas", label: "YouTube quotas confirmed", href: "/settings?section=quotas",
        state: f.quotas > 0 && f.quotas_confirmed === f.quotas ? "ok" : "todo",
        detail: f.quotas === 0 ? "no quota rows" : `${f.quotas_confirmed} of ${f.quotas} confirmed` };
  const authFailed: SetupCheck = { id: "auth-failed", label: "No channel with a failed authorization", href: "/channels",
    state: !f ? "todo" : f.channels_auth_failed === 0 ? "ok" : "todo",
    detail: !f ? "unknown" : f.channels_auth_failed === 0 ? "none" : plural(f.channels_auth_failed, "channel") };

  return {
    installation: [
      fromProbe("db", probe("Database")),
      fromProbe("n8n", probe("n8n"), config().N8N_EDITOR_URL),
      fromProbe("renderer", probe("Renderer"), "/operations"),
      { id: "notify", label: "Notification emails delivered", href: "/events?type=notification_undelivered",
        state: !f ? "todo" : modes.notify === "record_only" ? "warn" : f.undelivered_24h === 0 ? "ok" : "todo",
        detail: !f ? "unknown" : modes.notify === "record_only" ? "notifications are only recorded (record_only)"
          : f.undelivered_24h === 0 ? "none undelivered in 24 hours"
          : `${plural(f.undelivered_24h, "email")} not accepted in 24 hours: check the notify-smtp credential` },
    ],
    "web-app": [
      setting("operator_name", "Operator name", f?.operator_name),
      setting("notify_email", "Notification email", f?.notify_email),
      setting("web_base_url", "Web address in emails", f?.web_base_url),
    ],
    "channel-onboarding": [
      setting("timezone", "Time zone", f?.timezone),
      quotas,
      { id: "modes", label: "Drive and YouTube live",
        state: modes.drive === "live" && modes.youtube === "live" ? "ok" : "warn",
        detail: `Drive ${modes.drive ?? "unknown"}, YouTube ${modes.youtube ?? "unknown"}` },
      { id: "niche-named", label: "Approved niche with a channel name", href: "/niches?status=approved",
        state: !f ? "todo" : f.niches_named > 0 ? "ok" : "todo",
        detail: !f ? "unknown" : f.niches_approved === 0 ? "no approved niche yet"
          : `${f.niches_named} of ${f.niches_approved} approved named${f.niches_waiting ? `, ${f.niches_waiting} waiting for a channel` : ""}` },
      { id: "channels", label: "Channel registered", href: "/channels",
        state: !f ? "todo" : f.channels > 0 ? "ok" : "todo",
        detail: !f ? "unknown" : f.channels === 0 ? "none yet" : `${plural(f.channels, "channel")}, ${f.channels_active} active` },
      { id: "verified", label: "Channel authorizations verified", href: "/channels",
        state: !f || f.channels === 0 ? "todo" : f.channels_unverified === 0 ? "ok" : "todo",
        detail: !f ? "unknown" : f.channels === 0 ? "no channel yet"
          : f.channels_unverified === 0 ? "all verified" : `${plural(f.channels_unverified, "channel")} not verified` },
    ],
    "provider-keys": [
      capabilityCheck(caps, "llm", "Language model"),
      capabilityCheck(caps, "web_research", "Web research"),
      capabilityCheck(caps, "image", "Images"),
      capabilityCheck(caps, "tts", "Voiceover"),
      capabilityCheck(caps, "video_clip", "Video clips", true),
      capabilityCheck(caps, "embedding", "Embeddings", true),
      { id: "discovery", label: "Niche discovery completed", href: "/niches",
        state: f?.discovery_done ? "ok" : "todo", detail: f?.discovery_done ? "has run" : "not yet" },
    ],
    "provider-pricing": [
      { id: "prices", label: "Every active paid model has a price", href: "/settings?section=prices",
        state: unpriced.length === 0 ? "ok" : "todo",
        detail: unpriced.length === 0 ? "all priced" : `missing: ${unpriced.map((u) => `${u.provider} ${u.model}`).join(", ")}` },
      quotas,
      { id: "daily-cap", label: "Daily cap", href: "/settings?section=budget",
        state: has(f?.daily_cap_usd) ? "ok" : "todo", detail: has(f?.daily_cap_usd) ? `${f?.daily_cap_usd} USD` : "not set" },
    ],
    "startup-shutdown": [
      fromProbe("n8n", probe("n8n"), "/operations"),
      fromProbe("renderer", probe("Renderer"), "/operations"),
      { id: "scheduler", label: "Scheduled production on", href: "/operations",
        state: !s ? "todo" : s.scheduler_enabled ? "ok" : "warn", detail: !s ? "unknown" : s.scheduler_enabled ? "running" : "paused" },
      { id: "disk", label: "Disk space", href: "/operations",
        state: !s ? "todo" : s.disk_space_low ? "todo" : "ok", detail: !s ? "unknown" : s.disk_space_low ? "nearly full: production stopped" : "enough" },
    ],
    "backup-restore": [
      { ...fromProbe("backup", probe("Backups"), "/operations"), label: "Backup in the last 26 hours" },
    ],
    "failure-recovery": [
      { id: "stopped", label: "No stopped videos", href: "/videos?stopped=1",
        state: !s ? "todo" : s.stopped_videos === 0 ? "ok" : "warn", detail: !s ? "unknown" : s.stopped_videos === 0 ? "none" : plural(s.stopped_videos, "video") },
      { id: "leases", label: "No expired leases", href: "/operations",
        state: !s ? "todo" : s.expired_leases === 0 ? "ok" : "warn", detail: !s ? "unknown" : s.expired_leases === 0 ? "none" : plural(s.expired_leases, "video") },
      { id: "errors", label: "Errors in the last 24 hours", href: "/events?level=error",
        state: !f ? "todo" : f.errors_24h === 0 ? "ok" : "warn", detail: !f ? "unknown" : f.errors_24h === 0 ? "none" : plural(f.errors_24h, "error") },
      authFailed,
    ],
    "credential-rotation": [
      authFailed,
      { id: "auth-checked", label: "Channel sign-ins checked in the last 26 hours", href: "/channels",
        state: !f ? "todo" : f.oldest_auth_check_hours === null || f.oldest_auth_check_hours <= 26 ? "ok" : "warn",
        detail: !f ? "unknown" : f.oldest_auth_check_hours === null ? "no active or paused channel"
          : f.oldest_auth_check_hours <= 26 ? "all recent" : "at least one check is older: use Verify on the channel" },
    ],
  };
}
