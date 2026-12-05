import { createReadStream } from "node:fs";
import { Readable } from "node:stream";

import { config } from "@/server/config";
import { queryOne } from "@/server/db";
import { ALLOWED_MIME, parseRange, resolveWorkFile } from "@/server/files";
import { apiError } from "@/server/http";

export const dynamic = "force-dynamic";

// GET /api/assets/{id}/file: stream a local asset for preview (contracts/web-app.md, FR-1711).
// Session is checked by src/proxy.ts. 404 when the local copy is gone: the page links to Drive.
export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await params;
  if (!/^\d{1,18}$/.test(id)) return apiError(404, "not_found", "No such asset.");

  const asset = await queryOne<{ dir: string | null; relative_path: string; mime_type: string | null; drive_file_id: string | null }>(
    `SELECT video_work_dir(a.video_id) AS dir, a.relative_path, a.mime_type, a.drive_file_id
       FROM assets a JOIN videos v ON v.id = a.video_id AND v.channel_id = a.channel_id
      WHERE a.id = $1::bigint`, [id]);
  if (!asset) return apiError(404, "not_found", "No such asset.");
  if (!asset.mime_type || !ALLOWED_MIME.has(asset.mime_type)) {
    return apiError(415, "type_not_allowed", "This file type is not previewed.");
  }

  const file = await resolveWorkFile(config().WORK_ROOT, asset.dir, asset.relative_path);
  if (!file.ok && file.reason === "outside") {
    console.warn(JSON.stringify({ level: "warn", event: "asset_path_refused", asset_id: Number(id) }));
    return apiError(403, "path_not_allowed", "This file is outside the work folder.");
  }
  if (!file.ok) {
    return apiError(404, "file_missing", asset.drive_file_id
      ? "The local copy is gone; open it in Google Drive." : "The local copy is gone.");
  }

  const range = parseRange(request.headers.get("range"), file.size);
  if (range === "invalid") {
    return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${file.size}`, "Cache-Control": "private, no-store" } });
  }
  const start = range?.start ?? 0;
  const end = range?.end ?? file.size - 1;
  const headers = new Headers({
    "Content-Type": asset.mime_type,
    "Content-Length": String(file.size === 0 ? 0 : end - start + 1),
    "Accept-Ranges": "bytes",
    "Content-Disposition": "inline",
    "Cache-Control": "private, no-store",
  });
  if (range) headers.set("Content-Range", `bytes ${start}-${end}/${file.size}`);
  if (file.size === 0) return new Response(null, { status: 200, headers });
  const body = Readable.toWeb(createReadStream(file.path, { start, end })) as ReadableStream<Uint8Array>;
  return new Response(body, { status: range ? 206 : 200, headers });
}
