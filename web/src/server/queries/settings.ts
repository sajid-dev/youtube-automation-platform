import "server-only";

import { query } from "@/server/db";

// Configuration as the settings pages show it (FR-1705). Read only: changes go through
// POST /api/settings to n8n ui-settings. None of these tables holds a key or token.

// The settings the Operator may change, in page order. apply_settings() in the database holds the same list.
export const EDITABLE_SETTINGS: readonly { key: string; hint: string; text?: boolean }[] = [
  { key: "timezone", hint: "IANA name, e.g. Europe/London", text: true },
  { key: "operator_name", hint: "recorded on every approval", text: true },
  { key: "notify_email", hint: "where notifications go", text: true },
  { key: "daily_start_time", hint: "HH:MM", text: true },
  { key: "daily_total", hint: "videos a day" },
  { key: "daily_mix", hint: '{"short":2,"long":1}' },
  { key: "daily_cap_usd", hint: "at most 30; below 15 is for test runs" },
  { key: "cap_per_video_usd", hint: '{"short":5,"long":10}; at most 10' },
  { key: "estimated_cost_usd", hint: "used before a video starts" },
  { key: "resume_budget_blocked", hint: "true: blocked videos resume on the next budget day" },
  { key: "niche_discovery_cap_usd", hint: "per niche discovery run" },
  { key: "max_parallel_videos", hint: "videos produced at once" },
  { key: "max_attempts", hint: "attempts per stage" },
  { key: "retry_base_seconds", hint: "first retry delay" },
  { key: "lease_minutes", hint: "how long a run may hold a video" },
  { key: "duration_range_s", hint: '{"short":[30,60],"long":[300,600]}' },
  { key: "clip_limit", hint: "generated clips per video" },
  { key: "caption_tolerance_ms", hint: "validation" },
  { key: "quality_thresholds", hint: "validation" },
  { key: "topic_similarity_threshold", hint: "duplicate topics by wording" },
  { key: "semantic_similarity_threshold", hint: "duplicate topics by meaning (0.5–0.99)" },
  { key: "review_reminder_hours", hint: "reminder for waiting videos" },
  { key: "work_retention_days", hint: "local copies of finished videos" },
  { key: "min_free_disk_gb", hint: "production stops below this" },
  { key: "scheduler_enabled", hint: "false stops scheduled production" },
  { key: "script_rewrite_limit", hint: "" },
  { key: "image_regenerate_limit", hint: "" },
  { key: "voice_speed_range", hint: "" },
  { key: "clip_duration_s", hint: "" },
  { key: "clip_poll_seconds", hint: "" },
  { key: "render_quality", hint: '{"crf":20,"preset":"medium"}' },
  { key: "render_poll_seconds", hint: "" },
  { key: "publish_poll_seconds", hint: "" },
  { key: "web_base_url", hint: "address used in emails", text: true },
];

export type AllocationRow = { id: number; slug: string; display_name: string; daily_budget_usd: number | null };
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
      `SELECT id, slug, display_name, daily_budget_usd FROM channels WHERE status <> 'system' ORDER BY display_name, id`),
  ]);
  return { values: new Map(rows.map((r) => [r.key, r.value])), channels };
}

export async function providersPage() {
  const [configs, prices, quotas] = await Promise.all([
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
  ]);
  return { configs, prices, quotas };
}
