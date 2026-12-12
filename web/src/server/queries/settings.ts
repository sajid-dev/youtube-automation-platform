import "server-only";

import type { BudgetPeriod } from "@/lib/format";
import { query } from "@/server/db";

// Configuration as the settings pages show it (FR-1705). Read only: changes go through
// POST /api/settings to n8n ui-settings. None of these tables holds a key or token.

// The settings the Operator may change, in page order. apply_settings() in the database holds the same list.
export const SETTING_GROUPS = [
  { id: "general", title: "General", description: "Who operates this installation and where messages go." },
  { id: "schedule", title: "Schedule and output", description: "When production runs and how many videos it makes." },
  { id: "budget", title: "Budget", description: "Spending limits per day, per video and per discovery run." },
  { id: "content", title: "Content and quality", description: "Video length, regeneration limits, validation and rendering." },
  { id: "topics", title: "Topics", description: "How close two topics may be before one counts as a duplicate." },
  { id: "reliability", title: "Retries and polling", description: "Attempts, leases and how often long jobs are checked." },
  { id: "housekeeping", title: "Reminders and housekeeping", description: "Review reminders, local copies and disk space." },
] as const;

export type SettingGroup = (typeof SETTING_GROUPS)[number]["id"];

export const EDITABLE_SETTINGS: readonly { key: string; hint: string; group: SettingGroup; text?: boolean }[] = [
  { key: "timezone", hint: "IANA name, e.g. America/Chicago. The one time zone: planning, the budget day, scheduled jobs, backups and the times on these pages", group: "general", text: true },
  { key: "operator_name", hint: "Recorded on every approval", group: "general", text: true },
  { key: "notify_email", hint: "Where notifications go", group: "general", text: true },
  { key: "web_base_url", hint: "Address used in emails", group: "general", text: true },
  { key: "scheduler_enabled", hint: "false stops scheduled production", group: "schedule" },
  { key: "daily_plan_enabled", hint: "true: the daily plan creates stories by itself; false: only the Stories page does", group: "schedule" },
  { key: "daily_start_time", hint: "HH:MM", group: "schedule", text: true },
  { key: "daily_total", hint: "Videos a day", group: "schedule" },
  { key: "daily_mix", hint: '{"short":2,"long":1}', group: "schedule" },
  { key: "max_parallel_videos", hint: "Videos produced at once", group: "schedule" },
  { key: "daily_cap_usd", hint: "All AI spend in a day; channel budgets cannot add up to more. Empty: 100", group: "budget" },
  { key: "cap_per_video_usd", hint: "The most one video may cost, by format. Empty: 100", group: "budget" },
  { key: "estimated_cost_usd", hint: "Used before a video starts", group: "budget" },
  { key: "resume_budget_blocked", hint: "true: blocked videos resume on the next budget day", group: "budget" },
  { key: "niche_discovery_cap_usd", hint: "Per niche discovery run. Empty: 100", group: "budget" },
  { key: "duration_range_s", hint: '{"short":[30,60],"long":[300,600]}', group: "content" },
  { key: "script_rewrite_limit", hint: "Script rewrites per video", group: "content" },
  { key: "image_regenerate_limit", hint: "Image regenerations per scene", group: "content" },
  { key: "voice_speed_range", hint: "Allowed narration speed", group: "content" },
  { key: "clip_limit", hint: "Generated clips per video", group: "content" },
  { key: "clip_duration_s", hint: "Length of a generated clip", group: "content" },
  { key: "caption_tolerance_ms", hint: "Caption timing validation", group: "content" },
  { key: "quality_thresholds", hint: "Quality validation", group: "content" },
  { key: "render_quality", hint: '{"crf":20,"preset":"medium"}', group: "content" },
  { key: "topic_similarity_threshold", hint: "Duplicate topics by wording", group: "topics" },
  { key: "semantic_similarity_threshold", hint: "Duplicate topics by meaning (0.5–0.99)", group: "topics" },
  { key: "max_attempts", hint: "Attempts per stage", group: "reliability" },
  { key: "retry_base_seconds", hint: "First retry delay", group: "reliability" },
  { key: "lease_minutes", hint: "How long a run may hold a video", group: "reliability" },
  { key: "clip_poll_seconds", hint: "How often clip jobs are checked", group: "reliability" },
  { key: "render_poll_seconds", hint: "How often render jobs are checked", group: "reliability" },
  { key: "publish_poll_seconds", hint: "How often uploads are checked", group: "reliability" },
  { key: "review_reminder_hours", hint: "Reminder for waiting videos", group: "housekeeping" },
  { key: "work_retention_days", hint: "Local copies of finished videos", group: "housekeeping" },
  { key: "min_free_disk_gb", hint: "Production stops below this", group: "housekeeping" },
];

export type AllocationRow = {
  id: number; slug: string; display_name: string; budget_usd: number | null; budget_period: BudgetPeriod;
};
export type VoiceRow = { id: number; slug: string; display_name: string; voice_id: string | null };
export type ProviderConfigRow = {
  id: number; capability: string; route: string; channel_id: number | null; channel_slug: string | null;
  provider: string; model: string; params: Record<string, unknown>; is_active: boolean; fallback_for: number | null;
};
export type PriceRow = { id: number; provider: string; model: string; unit: string; usd_per_unit: number; effective_from: string };
export type QuotaRow = {
  id: number; provider: string; bucket: string; method: string; unit_cost: number; daily_limit: number; confirmed: boolean;
};

export async function settingsPage() {
  const [rows, channels] = await Promise.all([
    query<{ key: string; value: unknown }>(`SELECT key, value FROM settings WHERE key = ANY($1::text[])`,
      [EDITABLE_SETTINGS.map((s) => s.key)]),
    query<AllocationRow>(
      `SELECT id, slug, display_name, budget_usd, budget_period::text AS budget_period FROM channels WHERE status <> 'system' ORDER BY display_name, id`),
  ]);
  return { values: new Map(rows.map((r) => [r.key, r.value])), channels };
}

export async function providersPage() {
  const [configs, prices, quotas, voices] = await Promise.all([
    query<ProviderConfigRow>(
      `SELECT p.id, p.capability, p.route, p.channel_id, c.slug AS channel_slug, p.provider, p.model, p.params,
              p.is_active, p.fallback_for
         FROM provider_configs p LEFT JOIN channels c ON c.id = p.channel_id
        ORDER BY p.capability, p.route, p.channel_id NULLS FIRST, p.id`),
    query<PriceRow>(
      `SELECT id, provider, model, unit, usd_per_unit, to_char(effective_from, 'YYYY-MM-DD') AS effective_from
         FROM provider_pricing ORDER BY provider, model, unit, effective_from DESC LIMIT 500`),
    query<QuotaRow>(
      `SELECT id, provider, bucket, method, unit_cost, daily_limit, confirmed FROM provider_quotas
        ORDER BY provider, bucket, method`),
    query<VoiceRow>(
      `SELECT id, slug, display_name, voice ->> 'voice_id' AS voice_id FROM channels WHERE status <> 'system' ORDER BY display_name, id`),
  ]);
  return { configs, prices, quotas, voices };
}
