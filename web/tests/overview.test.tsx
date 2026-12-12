import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { BudgetMeter, StatusBar } from "@/components/overview";
import { statusTone } from "@/components/status-badge";

// T161: the Overview's status bar and budget meter.
describe("Overview pieces", () => {
  it("groups statuses into colours", () => {
    expect(statusTone("failed")).toBe("bad");
    expect(statusTone("ready_for_review")).toBe("attention");
    expect(statusTone("producing")).toBe("busy");
    expect(statusTone("published")).toBe("ok");
    expect(statusTone("planned")).toBe("neutral");
    expect(statusTone(null)).toBe("neutral");
  });

  it("splits the status bar by count and lists each status once", () => {
    const html = renderToStaticMarkup(<StatusBar items={[{ status: "planned", count: 3 }, { status: "failed", count: 1 }]} />);
    expect(html).toContain('x="0%" width="75%"');
    expect(html).toContain('x="75%" width="25%"');
    expect(html).not.toContain("style="); // the CSP drops inline styles
    expect(html.match(/data-status="planned" data-count="3"/g)).toHaveLength(1);
    expect(html).toContain('data-status="failed" data-count="1"');
  });

  it("draws nothing when there are no videos", () => {
    expect(renderToStaticMarkup(<StatusBar items={[]} />)).toBe("");
  });

  it("shows spent and reserved against the cap, capped at 100%", () => {
    const html = renderToStaticMarkup(<BudgetMeter cap={30} spent={6} reserved={3} />);
    expect(html).toContain("30% used");
    expect(html).toContain('aria-valuenow="9"');
    expect(html).toContain('width="20%"');
    expect(html).toContain('x="20%" width="10%"');
    expect(html).not.toContain("style=");
    const over = renderToStaticMarkup(<BudgetMeter cap={10} spent={12} reserved={0} />);
    expect(over).toContain("100% used");
    expect(over).toContain("fill-destructive");
  });
});
