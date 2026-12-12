import { describe, expect, it } from "vitest";

import { permissionFor, routePermissions } from "@/lib/permissions";
import { progressHeadline, productionDone, progressSteps } from "@/lib/progress";
import { scriptBlocks, storyState, storySteps } from "@/lib/story";
import { StoryBody } from "@/server/schemas";

const base = { story_approved_at: null, skip_reason: null };

describe("stories (FR-1722-FR-1726)", () => {
  it("names the state of a story", () => {
    expect(storyState({ ...base, status: "story_review" })).toBe("waiting_approval");
    expect(storyState({ ...base, status: "producing" })).toBe("writing");
    expect(storyState({ ...base, status: "failed" })).toBe("stopped");
    expect(storyState({ ...base, status: "published", story_approved_at: new Date() })).toBe("approved");
    expect(storyState({ ...base, status: "abandoned", skip_reason: "Story rejected: dull" })).toBe("rejected");
    expect(storyState({ ...base, status: "abandoned" })).toBe("rejected");
    expect(storyState({ ...base, status: "skipped", skip_reason: "budget: too little left" })).toBe("stopped");
  });

  it("shows the five story steps done while approval is awaited, and nothing after them", () => {
    const video = { status: "story_review", current_stage: "images" };
    expect(storySteps(video, []).map((s) => s.state)).toEqual(["done", "done", "done", "done", "done"]);
    expect(progressSteps(video, []).find((s) => s.stage === "images")?.state).toBe("pending");
    expect(productionDone(progressSteps(video, []))).toBe(5);
    expect(progressHeadline(video)).toBe("Story ready. Waiting for your approval");
  });

  it("accepts 1 to 10 stories and notes for changes, and asks the right permission", () => {
    const create = (short: number, long: number) => StoryBody.safeParse({ action: "create_stories", channel_id: 3, short, long }).success;
    expect([create(1, 0), create(5, 5), create(0, 0), create(8, 3), create(-1, 2)]).toEqual([true, true, false, false, false]);
    expect(StoryBody.safeParse({ action: "approve_story", video_id: 4 }).success).toBe(true);
    expect(StoryBody.safeParse({ action: "request_story_changes", video_id: 4, notes: "no" }).success).toBe(false);
    expect(StoryBody.safeParse({ action: "reject_story", video_id: 4, reason: "Not accurate" }).success).toBe(true);
    expect(permissionFor("stories", { action: "create_stories" })).toBe("produce_videos");
    expect(permissionFor("stories", { action: "approve_story" })).toBe("review_videos");
    expect(permissionFor("stories", { action: "publish" })).toBeNull();
    expect(routePermissions("stories").sort()).toEqual(["produce_videos", "review_videos"]);
  });

  it("shows the script without its file header, with headings marked", () => {
    expect(scriptBlocks("---\nvideo_id: 87\n---\n\n# Title\n\nFirst line. [s1]\n\n## A part\n\nMore.\n")).toEqual([
      { heading: true, text: "Title" }, { heading: false, text: "First line. [s1]" },
      { heading: true, text: "A part" }, { heading: false, text: "More." },
    ]);
  });
});
