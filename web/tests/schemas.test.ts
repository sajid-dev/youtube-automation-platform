import { describe, expect, it } from "vitest";

import { ActionBody, DecisionBody, OperationsBody, SettingsBody, ViolationBody } from "@/server/schemas";

const H = "a".repeat(64);
const video = { subject_type: "video", subject_id: 42, contains_synthetic_media: true, video_sha256: H, metadata_sha256: H };

describe("decision body (review-webhooks.md)", () => {
  it("accepts the documented video decisions", () => {
    expect(DecisionBody.safeParse({ ...video, decision: "approve_publish_now" }).success).toBe(true);
    expect(DecisionBody.safeParse({ ...video, decision: "approve_publish_at", publish_at: "2026-12-05T18:00" }).success).toBe(true);
    expect(DecisionBody.safeParse({ ...video, decision: "reject", reason: "Wrong facts" }).success).toBe(true);
    expect(DecisionBody.safeParse({ subject_type: "niche", subject_id: 3, decision: "approve" }).success).toBe(true);
    expect(DecisionBody.safeParse({ subject_type: "niche", subject_id: 3, decision: "approve", channel_name: "Kitchen Physics" }).success).toBe(true);
  });

  it.each<[unknown, string]>([
    [{ ...video, decision: "approve_publish_at" }, "publish_at missing"],
    [{ ...video, decision: "approve_publish_now", publish_at: "2026-12-05T18:00" }, "publish_at not allowed"],
    [{ ...video, decision: "reject" }, "reason missing"],
    [{ ...video, decision: "reject", reason: "no" }, "reason too short"],
    [{ ...video, decision: "approve_publish_now", video_sha256: "abc" }, "bad hash"],
    [{ ...video, decision: "approve" }, "niche decision on a video"],
    [{ ...video, decision: "approve_publish_now", subject_id: -1 }, "bad id"],
    [{ ...video, decision: "approve_publish_now", extra: 1 }, "unknown field"],
    [{ subject_type: "niche", subject_id: 3, decision: "reject" }, "niche reject without reason"],
    [{ subject_type: "user", subject_id: 3, decision: "approve" }, "unknown subject"],
    [{ subject_type: "niche", subject_id: 3, decision: "reject", reason: "not now", channel_name: "X" }, "channel name on a rejection"],
    [{ subject_type: "channel_link", subject_id: 3, decision: "approve", channel_name: "X" }, "channel name on a link"],
    [{ subject_type: "niche", subject_id: 3, decision: "approve", channel_name: "!!!" }, "channel name without letters"],
    [{ subject_type: "niche", subject_id: 3, decision: "approve", channel_name: "x".repeat(101) }, "channel name too long"],
  ])("rejects %j (%s)", (body: unknown) => {
    expect(DecisionBody.safeParse(body).success).toBe(false);
  });
});

describe("action body", () => {
  it("accepts every documented action", () => {
    for (const body of [
      { action: "retry_video", subject_id: 1 }, { action: "abandon_video", subject_id: 1 },
      { action: "run_niche_discovery" }, { action: "verify_channel", subject_id: 2 },
      { action: "pause_channel", subject_id: 2 }, { action: "resume_channel", subject_id: 2 },
      { action: "produce_now", subject_id: 2, format: "short" },
      { action: "set_channel_name", subject_id: 4, channel_name: "Kitchen Physics" },
      { action: "suggest_channel_names", subject_id: 4 },
      { action: "research_niche", niche_name: "Deep sea animals" }, { action: "generate_niche_image", subject_id: 4 },
      { action: "create_channel_workflow", subject_id: 4 },
      { action: "force_channel_name", subject_id: 4, channel_name: "Kitchen Chemistry" },
    ]) expect(ActionBody.safeParse(body).success).toBe(true);
  });
  it("rejects unknown actions and missing fields", () => {
    for (const body of [{ action: "delete_everything" }, { action: "produce_now", subject_id: 2 },
      { action: "retry_video" }, { action: "run_niche_discovery", subject_id: 1 },
      { action: "set_channel_name", subject_id: 4 }, { action: "suggest_channel_names" }, { action: "suggest_channel_names", subject_id: 4, count: 9 }, { action: "set_channel_name", subject_id: 4, channel_name: " " },
      { action: "create_channel_workflow" }, { action: "create_channel_workflow", subject_id: 4, workflow_id: "X" },
      { action: "research_niche", niche_name: "ab" }, { action: "research_niche", niche_name: "x".repeat(101) },
      { action: "research_niche" }, { action: "generate_niche_image" },
      { action: "force_channel_name", subject_id: 4 }, { action: "force_channel_name", subject_id: 4, channel_name: "x".repeat(101) }, null, "x"]) {
      expect(ActionBody.safeParse(body).success).toBe(false);
    }
  });
});

describe("operations body", () => {
  it("accepts the controls and bulk recovery", () => {
    for (const body of [{ action: "pause_production" }, { action: "request_backup" }, { action: "retry_videos", subject_ids: [1, 2] }])
      expect(OperationsBody.safeParse(body).success).toBe(true);
  });
  it.each<[unknown, string]>([
    [{ action: "retry_videos", subject_ids: [] }, "no IDs"],
    [{ action: "retry_videos", subject_ids: Array.from({ length: 51 }, (_, i) => i + 1) }, "over 50"],
    [{ action: "retry_videos", subject_ids: [1, 1] }, "duplicates"],
    [{ action: "pause_production", subject_ids: [1] }, "IDs on a control"],
    [{ action: "approve_videos", subject_ids: [1] }, "no bulk approval"],
  ])("rejects %j (%s)", (body: unknown) => {
    expect(OperationsBody.safeParse(body).success).toBe(false);
  });
});

describe("settings body", () => {
  it("accepts settings and provider rows", () => {
    expect(SettingsBody.safeParse({ kind: "settings", changes: { daily_cap_usd: 25, daily_mix: { short: 2, long: 1 } } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "provider_pricing", changes: { provider: "fal", model: "m", unit: "image", usd_per_unit: 0.04, effective_from: "2026-12-01" } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "provider_quota", changes: { provider: "youtube", bucket: "youtube_default", method: "videos.insert", unit_cost: 1600, daily_limit: 10000, confirmed: true } }).success).toBe(true);
  });
  it("accepts channel allocations and model token limits", () => {
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: 12, budget_period: "day" } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "channel_voice", changes: { channel_id: 3, voice_id: "21m00Tcm4TlvDq8ikWAM" } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "channel_voice", changes: { channel_id: 3, voice_id: null } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "channel_voice", changes: { channel_id: 3, voice_id: "sk_0123456789" } }).success).toBe(false);
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: 300, budget_period: "month" } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: 2000, budget_period: "year" } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: null } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "provider_config", changes: { capability: "llm", route: "default", provider: "anthropic", model: "m", params: { max_tokens: 4000 }, is_active: true } }).success).toBe(true);
  });
  it("leaves the size of a channel budget to the database, and refuses unknown periods and the old field (FR-1411)", () => {
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: 100, budget_period: "day" } }).success).toBe(true);
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: 0, budget_period: "day" } }).success).toBe(false);
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, budget_usd: 5, budget_period: "week" } }).success).toBe(false);
    expect(SettingsBody.safeParse({ kind: "channel_allocation", changes: { channel_id: 3, daily_budget_usd: 12 } }).success).toBe(false);
  });
  it("refuses any secret-looking field (FR-1707)", () => {
    expect(SettingsBody.safeParse({ kind: "settings", changes: { anthropic_api_key: "sk-x" } }).success).toBe(false);
    expect(SettingsBody.safeParse({ kind: "provider_config", changes: { capability: "llm", route: "default", provider: "anthropic", model: "m", params: { auth: { token: "x" } }, is_active: true } }).success).toBe(false);
  });
  it("refuses an empty change set and an unknown kind", () => {
    expect(SettingsBody.safeParse({ kind: "settings", changes: {} }).success).toBe(false);
    expect(SettingsBody.safeParse({ kind: "users", changes: { a: 1 } }).success).toBe(false);
  });
});

describe("ViolationBody", () => {
  const report = { action: "report", video_id: 1, violation_type: "strike", notice: "Your video was removed." };
  it("accepts a report, a retry and a lesson decision", () => {
    expect(ViolationBody.safeParse(report).success).toBe(true);
    expect(ViolationBody.safeParse({ action: "retry", report_id: 2 }).success).toBe(true);
    expect(ViolationBody.safeParse({ action: "decide_lesson", lesson_id: 3, decision: "approve", scope: "all" }).success).toBe(true);
  });
  it("refuses an unknown type, a short notice and extra fields", () => {
    for (const bad of [{ ...report, violation_type: "ban" }, { ...report, notice: "short" }, { ...report, extra: 1 },
      { action: "decide_lesson", lesson_id: 3, decision: "approve", text: "no" }]) {
      expect(ViolationBody.safeParse(bad).success).toBe(false);
    }
  });
});
