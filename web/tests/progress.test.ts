import { describe, expect, it } from "vitest";

import { productionDone, progressHeadline, progressSteps } from "@/lib/progress";

const run = (id: number, stage: string, status: string) => ({ id, stage, status });
const states = (video: { status: string; current_stage: string | null }, runs: ReturnType<typeof run>[] = []) =>
  Object.fromEntries(progressSteps(video, runs).map((s) => [s.stage, s.state]));

describe("video progress", () => {
  it("shows the stages before the current one as done and the current one by its latest run", () => {
    const video = { status: "producing", current_stage: "images" };
    const out = states(video, [run(1, "video_clips", "succeeded"), run(2, "images", "failed"), run(3, "images", "running")]);
    expect([out.storyboard, out.images, out.video_clips]).toEqual(["done", "running", "pending"]);
    expect(productionDone(progressSteps(video, []))).toBe(5);
    expect(progressHeadline(video)).toBe("Step 6 of 16: Images");
  });

  it("says whether a stopped or retried stage moves by itself", () => {
    const runs = [run(1, "images", "budget_blocked")];
    expect(states({ status: "budget_blocked", current_stage: "images" }, runs).images).toBe("blocked");
    expect(states({ status: "producing", current_stage: "images" }, runs).images).toBe("retrying");
    expect(states({ status: "failed", current_stage: "render" }, [run(2, "render", "failed")]).render).toBe("failed");
    expect(states({ status: "producing", current_stage: "research" }).research).toBe("queued");
  });

  it("has the content check between the quality check and packaging", () => {
    const out = states({ status: "producing", current_stage: "compliance" }, [run(1, "package", "succeeded")]);
    expect([out.validate, out.compliance, out.package]).toEqual(["done", "queued", "pending"]);
    expect(progressHeadline({ status: "producing", current_stage: "compliance" })).toBe("Step 14 of 16: Content check");
  });

  it("counts production as complete from review on, and publishing as done only when published", () => {
    const review = { status: "ready_for_review", current_stage: "upload" };
    expect(productionDone(progressSteps(review, [run(1, "video_clips", "skipped")]))).toBe(16);
    expect(states(review, [run(1, "video_clips", "skipped")])).toMatchObject({ video_clips: "skipped", upload: "pending" });
    expect(states({ status: "published", current_stage: "publish" })).toMatchObject({ upload: "done", publish: "done" });
    expect(states({ status: "publishing", current_stage: "publish" }, [run(2, "publish", "waiting")])).toMatchObject({ upload: "done", publish: "waiting" });
    expect(productionDone(progressSteps({ status: "planned", current_stage: null }, []))).toBe(0);
  });
});
