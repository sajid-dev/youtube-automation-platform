import "server-only";

import { config } from "@/server/config";
import { query, queryOne } from "@/server/db";
import { resolveWorkFile, readSmallText } from "@/server/files";

// Topic and content views (read only; script and storyboard review is view-only).

export type TopicRow = {
  id: number; channel_slug: string; channel_name: string; pillar_key: string; title: string; summary: string | null;
  status: string; selection_score: number | null; rejection_reason: string | null; updated_at: Date;
};
export const TOPIC_STATUSES = ["candidate", "selected", "used", "rejected", "discarded"] as const;

export const TOPIC_PAGE_SIZE = 50;

const TOPIC_WHERE = `
      WHERE ($1::bigint IS NULL OR t.channel_id = $1::bigint) AND ($2::text IS NULL OR t.status::text = $2::text)
        AND ($3::text IS NULL OR t.title ILIKE '%' || $3 || '%')`;

export async function listTopics(channelId?: number, status?: string, q?: string, page = 1): Promise<{ rows: TopicRow[]; total: number }> {
  const params = [channelId ?? null, status ?? null, q ?? null];
  const [rows, count] = await Promise.all([
    query<TopicRow>(
      `SELECT t.id, c.slug AS channel_slug, c.display_name AS channel_name, t.pillar_key, t.title, t.summary,
              t.status::text AS status, t.selection_score, t.rejection_reason, t.updated_at
         FROM topics t JOIN channels c ON c.id = t.channel_id ${TOPIC_WHERE}
        ORDER BY t.updated_at DESC, t.id DESC LIMIT $4 OFFSET $5`, [...params, TOPIC_PAGE_SIZE, (page - 1) * TOPIC_PAGE_SIZE]),
    queryOne<{ total: number }>(`SELECT count(*) AS total FROM topics t ${TOPIC_WHERE}`, params),
  ]);
  return { rows, total: count!.total };
}

export type SceneRow = {
  scene_no: number; narration: string; planned_duration_ms: number | null; audio_duration_ms: number | null;
  visual_type: string; visual_prompt: string | null; motion: string | null; onscreen_text: string | null;
};
export type AssetRow = {
  id: number; asset_type: string; relative_path: string; mime_type: string | null; drive_file_id: string | null;
  bytes: number | null; version: number | null; scene_id: number | null;
};
export type TextAsset = { asset: AssetRow; text: string | null };

const TEXT_TYPES = ["script", "research_sources", "metadata", "captions_vtt", "captions_srt", "storyboard"] as const;

export async function videoContent(videoId: number) {
  const video = await queryOne<{ id: number; title: string | null; channel_slug: string; status: string; dir: string | null }>(
    `SELECT v.id, coalesce(v.title, t.title) AS title, c.slug AS channel_slug, v.status::text AS status,
            video_work_dir(v.id) AS dir
       FROM videos v JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id
      WHERE v.id = $1`, [videoId]);
  if (!video) return null;
  const [scenes, assets] = await Promise.all([
    query<SceneRow>(
      `SELECT scene_no, narration, planned_duration_ms, audio_duration_ms, visual_type::text AS visual_type,
              visual_prompt, motion, onscreen_text
         FROM scenes WHERE video_id = $1 ORDER BY scene_no`, [videoId]),
    query<AssetRow>(
      `SELECT a.id, a.asset_type, a.relative_path, a.mime_type, a.drive_file_id, a.bytes, a.version, a.scene_id
         FROM assets a JOIN videos v ON v.id = a.video_id AND v.channel_id = a.channel_id
        WHERE a.video_id = $1 ORDER BY a.asset_type, a.relative_path`, [videoId]),
  ]);
  const texts: Partial<Record<(typeof TEXT_TYPES)[number], TextAsset>> = {};
  for (const type of TEXT_TYPES) {
    const asset = [...assets].reverse().find((a) => a.asset_type === type);
    if (!asset) continue;
    const file = await resolveWorkFile(config().WORK_ROOT, video.dir, asset.relative_path);
    texts[type] = { asset, text: await readSmallText(file) };
  }
  return { video, scenes, assets, texts };
}

export type ResearchSource = { title: string; url: string | null; note: string | null };

// Accepts the research_sources file as an array or {sources: [...]}; keeps only http(s) links.
export function parseResearchSources(text: string | null): ResearchSource[] | null {
  if (!text) return null;
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return null;
  }
  const list = Array.isArray(data) ? data : (data as { sources?: unknown })?.sources;
  if (!Array.isArray(list)) return null;
  return list.slice(0, 200).map((item) => {
    const o = (item ?? {}) as Record<string, unknown>;
    const url = typeof o.url === "string" && /^https?:\/\//i.test(o.url) ? o.url : null;
    const title = typeof o.title === "string" ? o.title : url ?? "Untitled source";
    const note = typeof o.note === "string" ? o.note : typeof o.summary === "string" ? o.summary : null;
    return { title, url, note };
  });
}

export function driveLink(fileId: string | null): string | null {
  return fileId && /^[A-Za-z0-9_-]{10,200}$/.test(fileId) ? `https://drive.google.com/file/d/${fileId}/view` : null;
}
