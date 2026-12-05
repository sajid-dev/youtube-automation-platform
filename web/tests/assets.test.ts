import { mkdtemp, mkdir, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

import { ALLOWED_MIME, parseRange, resolveWorkFile } from "@/server/files";

let root: string;
let outside: string;

beforeAll(async () => {
  root = await mkdtemp(path.join(tmpdir(), "work-"));
  outside = await mkdtemp(path.join(tmpdir(), "outside-"));
  await mkdir(path.join(root, "ch", "video-001"), { recursive: true });
  await writeFile(path.join(root, "ch", "video-001", "final.mp4"), "0123456789");
  await writeFile(path.join(outside, "secret.txt"), "secret");
  await symlink(path.join(outside, "secret.txt"), path.join(root, "ch", "video-001", "link.mp4"));
  await symlink(path.join(root, "ch", "video-001", "final.mp4"), path.join(root, "ch", "video-001", "inner.mp4"));
});
afterAll(async () => {
  await rm(root, { recursive: true, force: true });
  await rm(outside, { recursive: true, force: true });
});

describe("work file resolution", () => {
  const dir = () => path.join(root, "ch", "video-001");
  it("serves a file inside the work root", async () => {
    expect(await resolveWorkFile(root, dir(), "final.mp4")).toMatchObject({ ok: true, size: 10 });
    expect(await resolveWorkFile(root, dir(), "inner.mp4")).toMatchObject({ ok: true });
  });
  it("refuses paths and symlinks that leave the work root", async () => {
    expect(await resolveWorkFile(root, dir(), "../../../etc/passwd")).toEqual({ ok: false, reason: "outside" });
    expect(await resolveWorkFile(root, dir(), "link.mp4")).toEqual({ ok: false, reason: "outside" });
    expect(await resolveWorkFile(root, "/etc", "passwd")).toEqual({ ok: false, reason: "outside" });
    expect(await resolveWorkFile(root, dir(), "/etc/passwd")).toEqual({ ok: false, reason: "outside" });
  });
  it("reports missing files, folders and unknown work dirs as missing", async () => {
    expect(await resolveWorkFile(root, dir(), "nope.mp4")).toEqual({ ok: false, reason: "missing" });
    expect(await resolveWorkFile(root, path.join(root, "ch"), "video-001")).toEqual({ ok: false, reason: "missing" });
    expect(await resolveWorkFile(root, null, "final.mp4")).toEqual({ ok: false, reason: "missing" });
  });
});

describe("range parsing", () => {
  it.each<[string | null, unknown]>([
    [null, null],
    ["bytes=0-3", { start: 0, end: 3 }],
    ["bytes=5-", { start: 5, end: 9 }],
    ["bytes=-4", { start: 6, end: 9 }],
    ["bytes=8-100", { start: 8, end: 9 }],
    ["bytes=10-", "invalid"],
    ["bytes=4-2", "invalid"],
    ["bytes=-0", "invalid"],
    ["items=0-1", "invalid"],
    ["bytes=0-1,4-5", null],
  ])("%s", (header, expected) => {
    expect(parseRange(header, 10)).toEqual(expected);
  });
});

it("allows only the contract's MIME types", () => {
  expect([...ALLOWED_MIME].sort()).toEqual(["application/json", "application/x-subrip", "audio/mpeg", "image/jpeg",
    "image/png", "image/webp", "text/markdown", "text/vtt", "video/mp4"]);
  expect(ALLOWED_MIME.has("text/html")).toBe(false);
});
