import { describe, expect, it } from "vitest";

import { type ChoiceRow, choiceChange, choiceLabel, choiceOptions, choiceStart } from "@/lib/provider-choice";

const row = (id: number, provider: string, model: string, extra: Partial<ChoiceRow> = {}): ChoiceRow => ({
  id, capability: "image", route: "default", channel_id: null, provider, model, params: {}, is_active: false, fallback_for: null, ...extra,
});

// "Provider in use" for images, clips and voice (operator request 2026-12-07).
describe("provider choice", () => {
  const unset = row(1, "fal", "set-at-setup");
  const nanoEl = row(2, "elevenlabs", "gemini-3-pro-image", { is_active: true });
  const nanoFal = row(3, "fal", "fal-ai/nano-banana-pro");
  const veo = row(8, "elevenlabs", "veo-3.1-fast-generate-001", { capability: "video_clip" });
  const rows = [
    unset, nanoEl, nanoFal, row(4, "mock", "mock"), row(5, "fal", "fal-ai/flux", { channel_id: 7 }),
    row(6, "fal", "cheap", { fallback_for: 2 }), row(7, "fal", "x", { route: "thumbnail" }),
    veo,
  ];

  it("offers the default configurations for all channels, without mocks, overrides, fallbacks or other routes", () => {
    expect(choiceOptions(rows, "image").map((r) => r.id)).toEqual([2, 3]);
    expect(choiceOptions(rows, "video_clip").map((r) => r.id)).toEqual([8]);
    expect(choiceOptions(rows, "tts")).toEqual([]);
  });

  it("keeps a placeholder only while its provider has no model, and starts on the provider in use", () => {
    expect(choiceOptions([unset], "image").map((r) => r.id)).toEqual([1]);
    const clipUnset = row(9, "elevenlabs", "set-at-setup", { capability: "video_clip", is_active: true });
    const options = choiceOptions([clipUnset, veo], "video_clip");
    expect(options.map((r) => r.id)).toEqual([8]);
    expect(choiceStart(options, clipUnset)).toBe(8);
    expect(choiceStart(choiceOptions(rows, "image"), nanoEl)).toBe(2);
    expect(choiceStart([], undefined)).toBeUndefined();
  });

  it("names provider and model, with the better-known model name", () => {
    expect(choiceLabel(nanoEl)).toBe("ElevenLabs · gemini-3-pro-image (Nano Banana Pro)");
    expect(choiceLabel(nanoFal)).toBe("fal.ai · fal-ai/nano-banana-pro (Nano Banana Pro)");
    expect(choiceLabel(veo)).toBe("ElevenLabs · veo-3.1-fast-generate-001 (Veo 3.1 Fast)");
    expect(choiceLabel(unset)).toBe("fal.ai · model not set yet");
  });

  it("saves the chosen configuration as active, and refuses one whose model is not set", () => {
    expect(choiceChange(nanoFal)).toEqual({ changes: { id: 3, capability: "image", route: "default", channel_id: null,
      provider: "fal", model: "fal-ai/nano-banana-pro", params: {}, is_active: true, fallback_for: null } });
    expect(choiceChange(unset)).toHaveProperty("refuse");
  });
});
