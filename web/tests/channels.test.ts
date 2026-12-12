import { describe, expect, it } from "vitest";

import { channelActions, driveFolderLink, n8nUrl, onboardingFormUrl } from "@/server/queries/channels";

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
    // From a niche page the link fills the hidden niche field and the name fields (query keys are field labels).
    expect(onboardingFormUrl("http://localhost:5678/", { id: 7, channel_name: "Kitchen & Physics", channel_slug: "kitchen-physics" }))
      .toBe("http://localhost:5678/form/channel-onboarding?niche=7&Display%20name=Kitchen%20%26%20Physics&Channel%20slug=kitchen-physics");
    // With the niche's channel workflow (FR-210) the form shows its ID too.
    expect(onboardingFormUrl("http://localhost:5678", { id: 7, channel_name: "K", channel_slug: "k", adapter_workflow_id: "AbC123" }))
      .toBe("http://localhost:5678/form/channel-onboarding?niche=7&Display%20name=K&Channel%20slug=k&Adapter%20workflow%20ID=AbC123");
  });

  it("links pages of the n8n editor", () => {
    expect(n8nUrl("http://localhost:5678/", "workflow/AbC")).toBe("http://localhost:5678/workflow/AbC");
    expect(n8nUrl("http://localhost:5678", "/home/credentials/Xy")).toBe("http://localhost:5678/home/credentials/Xy");
  });
});
