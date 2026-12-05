import "server-only";

import { realpath, stat, readFile } from "node:fs/promises";
import path from "node:path";

// Local files under the read-only /work mount (FR-1711). A file is served only if its real path,
// after resolving every symlink, stays inside WORK_ROOT.

export const ALLOWED_MIME = new Set([
  "video/mp4", "audio/mpeg", "image/png", "image/jpeg", "image/webp", "text/markdown", "text/vtt",
  "application/x-subrip", "application/json",
]);

export function isInside(root: string, target: string): boolean {
  const rel = path.relative(root, target);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

export type WorkFile = { ok: true; path: string; size: number } | { ok: false; reason: "missing" | "outside" };

export async function resolveWorkFile(workRoot: string, dir: string | null, relativePath: string | null): Promise<WorkFile> {
  if (!dir || !relativePath) return { ok: false, reason: "missing" };
  const lexicalRoot = path.resolve(workRoot);
  const candidate = path.resolve(dir, relativePath);
  if (!isInside(lexicalRoot, candidate)) return { ok: false, reason: "outside" };
  let root: string;
  let real: string;
  try {
    root = await realpath(lexicalRoot);
    real = await realpath(candidate);
  } catch {
    return { ok: false, reason: "missing" };
  }
  if (!isInside(root, real)) return { ok: false, reason: "outside" };
  const info = await stat(real);
  if (!info.isFile()) return { ok: false, reason: "missing" };
  return { ok: true, path: real, size: info.size };
}

// One `bytes=` range (start-end, start-, or -suffix). null = serve the whole file;
// "invalid" = 416. Multiple ranges are not supported and get the whole file.
export function parseRange(header: string | null, size: number): { start: number; end: number } | "invalid" | null {
  if (!header) return null;
  const m = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!m) return header.includes(",") ? null : "invalid";
  const [, a = "", b = ""] = m;
  if (a === "" && b === "") return "invalid";
  let start: number;
  let end: number;
  if (a === "") {
    const suffix = Number(b);
    if (suffix === 0) return "invalid";
    start = Math.max(size - suffix, 0);
    end = size - 1;
  } else {
    start = Number(a);
    end = b === "" ? size - 1 : Math.min(Number(b), size - 1);
  }
  if (!Number.isSafeInteger(start) || start >= size || end < start) return "invalid";
  return { start, end };
}

export async function readSmallText(file: WorkFile, maxBytes = 512 * 1024): Promise<string | null> {
  if (!file.ok || file.size > maxBytes) return null;
  return readFile(file.path, "utf8");
}
