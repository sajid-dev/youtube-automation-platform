import { describe, expect, it } from "vitest";

import { applyTestEnv } from "./env";

applyTestEnv();
const { executionLink } = await import("@/server/queries/status");
const { parseResearchSources, driveLink } = await import("@/server/queries/content");
const { dateParam, enumParam, intParam } = await import("@/lib/format");

describe("execution links", () => {
  const wf = { script_write: "StageScriptWr01" };
  it("builds the editor URL from the stage's workflow and the execution ID", () => {
    expect(executionLink(wf, "script_write", "123", "http://localhost:5678/")).toBe(
      "http://localhost:5678/workflow/StageScriptWr01/executions/123");
  });
  it("is null without an execution ID, an unknown stage, or odd characters", () => {
    expect(executionLink(wf, "script_write", null, "http://x")).toBeNull();
    expect(executionLink(wf, "render", "1", "http://x")).toBeNull();
    expect(executionLink(wf, "script_write", "1/../x", "http://x")).toBeNull();
    expect(executionLink({ script_write: "a b" }, "script_write", "1", "http://x")).toBeNull();
  });
});

describe("filter parameters", () => {
  it("accepts only well-formed values", () => {
    expect(intParam("42")).toBe(42);
    expect(intParam("4 OR 1=1")).toBeUndefined();
    expect(intParam(["1"])).toBeUndefined();
    expect(dateParam("2026-12-03")).toBe("2026-12-03");
    expect(dateParam("2026-13-45")).toBeUndefined();
    expect(enumParam("failed", ["failed", "planned"] as const)).toBe("failed");
    expect(enumParam("failed'--", ["failed"] as const)).toBeUndefined();
  });
});

describe("research sources", () => {
  it("keeps only http(s) links", () => {
    const parsed = parseResearchSources(JSON.stringify([
      { title: "Good", url: "https://example.org/a" },
      { title: "Script", url: "javascript:alert(1)" },
      { url: "http://example.org/b", summary: "s" },
    ]));
    expect(parsed).toEqual([
      { title: "Good", url: "https://example.org/a", note: null },
      { title: "Script", url: null, note: null },
      { title: "http://example.org/b", url: "http://example.org/b", note: "s" },
    ]);
    expect(parseResearchSources("{not json")).toBeNull();
    expect(parseResearchSources(JSON.stringify({ sources: [] }))).toEqual([]);
  });
  it("builds Drive links only from plausible file IDs", () => {
    expect(driveLink("1AbCdEfGhIjK_lm-no")).toBe("https://drive.google.com/file/d/1AbCdEfGhIjK_lm-no/view");
    expect(driveLink("../x")).toBeNull();
    expect(driveLink(null)).toBeNull();
  });
});
