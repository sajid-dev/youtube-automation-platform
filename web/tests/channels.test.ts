import { describe, expect, it } from "vitest";

import { channelActions, driveFolderLink, onboardingFormUrl } from "@/server/queries/channels";

describe("channel page helpers", () => {
  it("offers pause for active and auth_failed, resume only for paused, produce only for active", () => {
    expect(channelActions("active")).toEqual({ pause: true, resume: false, produce: true });
    expect(channelActions("auth_failed")).toEqual({ pause: true, resume: false, produce: false });
    expect(channelActions("paused")).toEqual({ pause: false, resume: true, produce: false });
    expect(channelActions("onboarding")).toEqual({ pause: false, resume: false, produce: false });
  });

  it("links only plausible Drive folder IDs", () => {
    expect(driveFolderLink("1AbC-def_ghiJKL")).toBe("https://drive.google.com/drive/folders/1AbC-def_ghiJKL");
    expect(driveFolderLink(null)).toBeNull();
    expect(driveFolderLink("short")).toBeNull();
    expect(driveFolderLink("../../evil?x=1")).toBeNull();
    expect(driveFolderLink("javascript:alert(1)//aaaaaaaa")).toBeNull();
  });

  it("builds the n8n onboarding form address from the editor URL", () => {
    expect(onboardingFormUrl("http://localhost:5678")).toBe("http://localhost:5678/form/channel-onboarding");
    expect(onboardingFormUrl("http://localhost:5679/")).toBe("http://localhost:5679/form/channel-onboarding");
  });
});
