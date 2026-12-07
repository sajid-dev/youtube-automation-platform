import { afterEach, describe, expect, it } from "vitest";

import { displayTimeZone, formatDateTime, setDisplayTimeZone } from "@/lib/format";

// The one time zone (2026-12-06): times are shown in settings.timezone, whatever the container runs in.
describe("display time zone", () => {
  afterEach(() => setDisplayTimeZone(null));

  it("shows times in the configured zone", () => {
    const t = new Date("2026-12-07T04:30:00Z");
    setDisplayTimeZone("America/Chicago");
    expect(formatDateTime(t)).toBe("6 Dec 2026, 22:30");
    setDisplayTimeZone("Europe/London");
    expect(formatDateTime(t)).toBe("7 Dec 2026, 04:30");
  });

  it("falls back to UTC when unset or unknown", () => {
    expect(setDisplayTimeZone(null)).toBe("UTC");
    expect(setDisplayTimeZone("Mars/Olympus")).toBe("UTC");
    expect(displayTimeZone()).toBe("UTC");
  });
});
