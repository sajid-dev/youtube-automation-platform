import { readFile } from "node:fs/promises";

import { config } from "@/server/config";
import { queryOne } from "@/server/db";
import { resolveWorkFile } from "@/server/files";
import { apiError } from "@/server/http";

export const dynamic = "force-dynamic";

// GET /api/niches/{id}/image (spec 027). Session is checked by src/proxy.ts.
export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await params;
  if (!/^\d{1,18}$/.test(id)) return apiError(404, "not_found", "No such image.");
  const niche = await queryOne<{ image_path: string | null }>(`SELECT image_path FROM niches WHERE id = $1::bigint`, [id]);
  const root = config().WORK_ROOT;
  const file = await resolveWorkFile(root, root, niche?.image_path ?? null);
  if (!file.ok && file.reason === "outside") {
    console.warn(JSON.stringify({ level: "warn", event: "niche_image_path_refused", niche_id: Number(id) }));
    return apiError(403, "path_not_allowed", "This file is outside the work folder.");
  }
  if (!file.ok) return apiError(404, "not_found", "No such image.");
  return new Response(new Uint8Array(await readFile(file.path)), {
    headers: { "Content-Type": "image/png", "Cache-Control": "private, no-store" },
  });
}
