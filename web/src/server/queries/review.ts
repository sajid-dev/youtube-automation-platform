import "server-only";

import { createHash } from "node:crypto";

import { config } from "@/server/config";
import { query, queryOne } from "@/server/db";
import { readSmallText, resolveWorkFile } from "@/server/files";

// Everything the Operator reviews before deciding on one video (FR-1203, FR-1708, SC-007). The hashes
// shown here travel with the decision; n8n refuses it when the stored files changed meanwhile.

export type ReviewHeader = {
  id: number; channel_name: string; channel_slug: string; language: string; format: string; status: string;
  title: string | null; spent_usd: number; cap_usd: number | null; drive_folder_id: string | null; dir: string | null;
  timezone: string | null;
};
export type ReviewAsset = {
  id: number; asset_type: string; relative_path: string; sha256: string | null; drive_file_id: string | null;
  duration_ms: number | null;
};
export type ReviewMetadata = { title: string; description: string; tags: string[]; hashtags: string[] };
export type QualityReport = {
  passed: boolean; checks: { name: string; passed: boolean; expected?: unknown; actual?: unknown }[];
};
export type CostReport = { total_usd: number; by_provider: Record<string, number>; by_stage: Record<string, number> };

export type ComplianceCheck = {
  id: number; verdict: "pass" | "fail"; round: number; created_at: string;
  findings: { category: string; target: string; detail: string; fix: string; scene_no?: number; url?: string }[];
};

// Newest first (spec 028).
export function complianceChecks(videoId: number) {
  return query<ComplianceCheck>(
    "SELECT id, verdict, round, findings, created_at FROM compliance_checks WHERE video_id = $1 ORDER BY id DESC", [videoId]);
}

function parseJson(text: string | null): unknown {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

export function parseMetadata(text: string | null): ReviewMetadata | null {
  const m = parseJson(text) as Record<string, unknown> | null;
  if (!m || typeof m.title !== "string" || typeof m.description !== "string") return null;
  return { title: m.title, description: m.description, tags: strings(m.tags), hashtags: strings(m.hashtags) };
}

export function sha256Hex(text: string): string {
  return createHash("sha256").update(text, "utf8").digest("hex");
}

export async function videoReview(videoId: number) {
  const video = await queryOne<ReviewHeader>(
    `SELECT v.id, c.display_name AS channel_name, c.slug AS channel_slug, c.language, v.format::text AS format,
            v.status::text AS status, coalesce(v.title, t.title) AS title, v.spent_usd,
            cap_usd('cap_per_video_usd', v.format::text) AS cap_usd, v.drive_folder_id,
            video_work_dir(v.id) AS dir, setting('timezone') #>> '{}' AS timezone
       FROM videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id
      WHERE v.id = $1`, [videoId]);
  if (!video) return null;
  const assets = await query<ReviewAsset>(
    `SELECT a.id, a.asset_type, a.relative_path, a.sha256, a.drive_file_id, a.duration_ms
       FROM assets a JOIN videos v ON v.id = a.video_id AND v.channel_id = a.channel_id
      WHERE a.video_id = $1 AND a.stored_at IS NOT NULL
        AND a.relative_path IN ('final_video.mp4', 'metadata.json', 'captions.vtt', 'thumbnail.png',
                                'thumbnail-9x16.png', 'quality_report.json', 'cost_report.json')
      ORDER BY a.relative_path`, [videoId]);
  const byPath = new Map(assets.map((a) => [a.relative_path, a]));
  const read = async (path: string) =>
    byPath.has(path) ? readSmallText(await resolveWorkFile(config().WORK_ROOT, video.dir, path)) : null;
  const [metadataText, qualityText, costText] = await Promise.all(
    [read("metadata.json"), read("quality_report.json"), read("cost_report.json")]);

  const metadataAsset = byPath.get("metadata.json") ?? null;
  // The text shown must be exactly the file whose hash the decision carries.
  const metadataCurrent = metadataText !== null && sha256Hex(metadataText) === metadataAsset?.sha256;
  return {
    video,
    finalVideo: byPath.get("final_video.mp4") ?? null,
    captions: byPath.get("captions.vtt") ?? null,
    thumbnails: ["thumbnail.png", "thumbnail-9x16.png"].map((p) => byPath.get(p)).filter((a): a is ReviewAsset => !!a),
    metadataAsset,
    metadata: metadataCurrent ? parseMetadata(metadataText) : null,
    quality: parseJson(qualityText) as QualityReport | null,
    cost: parseJson(costText) as CostReport | null,
    files: assets,
    compliance: await complianceChecks(videoId),
  };
}

export type VideoReview = NonNullable<Awaited<ReturnType<typeof videoReview>>>;
