import { z } from "zod";

import { BUDGET_PERIODS } from "@/lib/format";

// Request bodies of the write routes, mirroring contracts/review-webhooks.md. Validated before any
// call to n8n; n8n validates again against the database (this is only the first gate).
const id = z.number().int().positive();
const sha256 = z.string().regex(/^[0-9a-f]{64}$/, "64 lowercase hex characters");
const reason = z.string().trim().min(3).max(500);
const localDateTime = z.string().regex(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/, "local date-time YYYY-MM-DDTHH:MM");

const VideoDecision = z
  .object({
    subject_type: z.literal("video"),
    subject_id: id,
    decision: z.enum(["approve_publish_now", "approve_publish_at", "approve_keep_private", "reject"]),
    publish_at: localDateTime.nullish(),
    contains_synthetic_media: z.boolean(),
    reason: reason.nullish(),
    video_sha256: sha256,
    metadata_sha256: sha256,
  })
  .strict()
  .superRefine((v, ctx) => {
    if (v.decision === "approve_publish_at" && !v.publish_at) {
      ctx.addIssue({ code: "custom", path: ["publish_at"], message: "required for approve_publish_at" });
    }
    if (v.decision !== "approve_publish_at" && v.publish_at) {
      ctx.addIssue({ code: "custom", path: ["publish_at"], message: "only allowed with approve_publish_at" });
    }
    if (v.decision === "reject" && !v.reason) {
      ctx.addIssue({ code: "custom", path: ["reason"], message: "required when rejecting" });
    }
  });

// A niche's channel name (FR-209): 1-100 characters with at least one letter or digit.
const channelName = z.string().trim().min(1).max(100).regex(/[A-Za-z0-9]/, "needs at least one letter or digit");

const OtherDecision = z
  .object({
    subject_type: z.enum(["niche", "channel_link"]),
    subject_id: id,
    decision: z.enum(["approve", "reject"]),
    reason: reason.nullish(),
    channel_name: channelName.nullish(),
  })
  .strict()
  .superRefine((v, ctx) => {
    if (v.decision === "reject" && !v.reason) {
      ctx.addIssue({ code: "custom", path: ["reason"], message: "required when rejecting" });
    }
    if (v.channel_name && (v.subject_type !== "niche" || v.decision !== "approve")) {
      ctx.addIssue({ code: "custom", path: ["channel_name"], message: "only when approving a niche" });
    }
  });

export const DecisionBody = z.union([VideoDecision, OtherDecision]);

export const ActionBody = z.union([
  z.object({ action: z.enum(["retry_video", "abandon_video"]), subject_id: id }).strict(),
  z.object({ action: z.literal("run_niche_discovery") }).strict(),
  // Spec 027: research a typed niche; make (or retry) the image of an approved one.
  z.object({ action: z.literal("research_niche"), niche_name: z.string().trim().min(3).max(100) }).strict(),
  z.object({ action: z.literal("generate_niche_image"), subject_id: id }).strict(),
  z.object({ action: z.enum(["verify_channel", "pause_channel", "resume_channel"]), subject_id: id }).strict(),
  z.object({ action: z.literal("produce_now"), subject_id: id, format: z.enum(["short", "long"]) }).strict(),
  z.object({ action: z.literal("set_channel_name"), subject_id: id, channel_name: channelName }).strict(),
  z.object({ action: z.literal("suggest_channel_names"), subject_id: id }).strict(),
  // A niche's channel workflow in n8n (FR-210): create it once; force a new name (a new workflow).
  z.object({ action: z.literal("create_channel_workflow"), subject_id: id }).strict(),
  z.object({ action: z.literal("force_channel_name"), subject_id: id, channel_name: channelName }).strict(),
]);

// POST /api/stories -> n8n /webhook/ui/stories (FR-1722-FR-1726).
const storyCount = z.number().int().min(0).max(10);
const storyNotes = z.string().trim().min(3).max(2000);
export const StoryBody = z.union([
  z.object({ action: z.literal("create_stories"), channel_id: id, short: storyCount, long: storyCount }).strict()
    .refine((b) => b.short + b.long >= 1 && b.short + b.long <= 10, "Ask for 1 to 10 stories at a time."),
  z.object({ action: z.literal("approve_story"), video_id: id }).strict(),
  z.object({ action: z.literal("request_story_changes"), video_id: id, notes: storyNotes }).strict(),
  z.object({ action: z.literal("reject_story"), video_id: id, reason: storyNotes }).strict(),
]);

// POST /api/violations -> n8n /webhook/ui/violations (spec 029).
const lessonText = z.string().trim().min(10).max(300);
export const ViolationBody = z.union([
  z.object({
    action: z.literal("report"), video_id: id, violation_type: z.enum(["strike", "restriction", "removal", "other"]),
    notice: z.string().trim().min(10).max(5000), comment: z.string().trim().max(1000).optional(),
  }).strict(),
  z.object({ action: z.literal("retry"), report_id: id }).strict(),
  z.object({ action: z.literal("decide_lesson"), lesson_id: id, decision: z.enum(["approve", "reject"]),
    text: lessonText.optional(), scope: z.enum(["channel", "all"]).optional() }).strict(),
]);

// FR-1707: no field accepts an API key, token, password or secret.
// "max_tokens" is a model parameter, not a secret: a token name matches only as a whole word at the end.
const SECRET_KEY = /(api[_-]?key|secret|password|credential|(^|[_-])token$)/i;
function hasSecretKey(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(hasSecretKey);
  if (value && typeof value === "object") {
    return Object.entries(value).some(([k, v]) => SECRET_KEY.test(k) || hasSecretKey(v));
  }
  return false;
}
const noSecrets = <T>(v: T) => !hasSecretKey(v);
const NO_SECRETS = { message: "secret values are entered only in n8n credentials" };

const text = (max = 100) => z.string().trim().min(1).max(max);

export const SettingsBody = z
  .union([
    z.object({
      kind: z.literal("settings"),
      changes: z
        .record(z.string().regex(/^[a-z][a-z0-9_]{0,63}$/), z.json())
        .refine((c) => Object.keys(c).length >= 1 && Object.keys(c).length <= 30, "1 to 30 settings per request"),
    }).strict(),
    z.object({
      kind: z.literal("channel_allocation"),
      changes: z.object({
        channel_id: id,
        budget_usd: z.number().positive().nullable(),
        budget_period: z.enum(BUDGET_PERIODS).default("day"),
      }).strict(), // The database refuses budgets that together exceed the daily cap.
    }).strict(),
    z.object({
      kind: z.literal("channel_voice"),
      // Letters and digits only: an API key (sk_...) pasted here by mistake is refused. null removes the voice.
      changes: z.object({ channel_id: id, voice_id: z.string().trim().regex(/^[A-Za-z0-9]{1,64}$/, "A voice ID is letters and digits only.").nullable() }).strict(),
    }).strict(),
    z.object({
      kind: z.literal("provider_config"),
      changes: z.object({
        id: id.optional(),
        capability: z.enum(["llm", "web_research", "image", "video_clip", "tts", "embedding"]),
        route: text(64),
        channel_id: id.nullish(),
        provider: text(64),
        model: text(200),
        params: z.record(z.string(), z.json()),
        is_active: z.boolean(),
        fallback_for: id.nullish(),
      }).strict(),
    }).strict(),
    z.object({
      kind: z.literal("provider_pricing"),
      changes: z.object({
        provider: text(64),
        model: text(200),
        unit: z.enum(["input_mtok", "output_mtok", "cache_read_mtok", "cache_write_mtok", "web_search_1k", "image",
          "video_second", "tts_1k_chars", "embed_mtok"]),
        usd_per_unit: z.number().nonnegative().max(1_000_000),
        effective_from: z.iso.date(),
      }).strict(),
    }).strict(),
    z.object({
      kind: z.literal("provider_quota"),
      changes: z.object({
        provider: text(64),
        bucket: text(64),
        method: text(100),
        unit_cost: z.number().int().nonnegative(),
        daily_limit: z.number().int().nonnegative(),
        confirmed: z.boolean(),
      }).strict(),
    }).strict(),
  ])
  .refine(noSecrets, NO_SECRETS);

// POST /api/operations -> n8n /webhook/ui/operations (admin dashboard, FR-1712, FR-1715).
export const OperationsBody = z.union([
  z.object({ action: z.enum(["pause_production", "resume_production", "run_daily_plan", "run_housekeeping",
    "check_all_channels", "request_backup"]) }).strict(),
  z.object({
    action: z.enum(["retry_videos", "abandon_videos"]),
    subject_ids: z.array(id).min(1).max(50).refine((ids) => new Set(ids).size === ids.length, "IDs must be different"),
  }).strict(),
]);

export const EchoBody = z.record(z.string(), z.json());

export function describeIssues(error: z.ZodError): string {
  return error.issues
    .slice(0, 5)
    .map((i) => `${i.path.join(".") || "body"}: ${i.message}`)
    .join("; ");
}
