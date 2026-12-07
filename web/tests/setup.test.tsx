import { existsSync, readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { docLink, headingId, overall, setupDoc, SETUP_DOCS } from "@/lib/setup-docs";

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => <a href={href}>{children}</a>,
}));
const { Markdown } = await import("@/components/markdown");

const RUNBOOKS = fileURLToPath(new URL("../../docs/runbooks/", import.meta.url));
// The Docker test stage builds from ./web alone, without docs/runbooks: the file checks run in the repository.
const HAVE_RUNBOOKS = existsSync(RUNBOOKS);

describe("setup guide (FR-1717)", () => {
  it("shows every runbook once, in the agreed order", () => {
    expect(SETUP_DOCS.map((d) => d.id)).toEqual([
      "installation", "web-app", "channel-onboarding", "provider-keys", "provider-pricing",
      "startup-shutdown", "backup-restore", "failure-recovery", "credential-rotation",
    ]);
  });

  it.skipIf(!HAVE_RUNBOOKS)("has a tab for every runbook file", () => {
    const files = readdirSync(RUNBOOKS).filter((f) => f.endsWith(".md")).map((f) => f.replace(/\.md$/, "")).sort();
    expect([...SETUP_DOCS.map((d) => d.id)].sort()).toEqual(files);
  });

  it("opens the first runbook for an unknown or missing tab", () => {
    expect(setupDoc(undefined).id).toBe("installation");
    expect(setupDoc("../../.env").id).toBe("installation");
    expect(setupDoc("backup-restore").id).toBe("backup-restore");
  });

  it("maps runbook links into the page", () => {
    expect(docLink("provider-keys.md")).toEqual({ kind: "internal", href: "/setup?doc=provider-keys" });
    expect(docLink("channel-onboarding.md#re-authorization")).toEqual({ kind: "internal", href: "/setup?doc=channel-onboarding#re-authorization" });
    expect(docLink("#5-create-the-n8n-owner-account")).toEqual({ kind: "internal", href: "#5-create-the-n8n-owner-account" });
    expect(docLink("http://localhost:3000/settings?section=general")).toEqual({ kind: "internal", href: "/settings?section=general" });
    expect(docLink("http://localhost:3000")).toEqual({ kind: "internal", href: "/" });
    expect(docLink("https://console.cloud.google.com/")).toEqual({ kind: "external", href: "https://console.cloud.google.com/" });
    expect(docLink("http://localhost:5678/form/channel-onboarding").kind).toBe("external");
    expect(docLink("../../scripts/backup.sh")).toEqual({ kind: "text" });
    expect(docLink("javascript:alert(1)")).toEqual({ kind: "text" });
    expect(docLink("other.md")).toEqual({ kind: "text" });
  });

  it("gives headings GitHub-style anchors", () => {
    expect(headingId("4. Settings the stack needs before planning")).toBe("4-settings-the-stack-needs-before-planning");
    expect(headingId("Provider keys and sign-ins (n8n editor → Credentials)")).toBe("provider-keys-and-sign-ins-n8n-editor--credentials");
  });

  it("sums up a tab's checks", () => {
    const c = (state: "ok" | "warn" | "todo") => ({ id: state, label: state, state, detail: "" });
    expect(overall([])).toBe("ok");
    expect(overall([c("ok"), c("warn")])).toBe("warn");
    expect(overall([c("warn"), c("todo"), c("ok")])).toBe("todo");
  });

  it("renders Markdown without running its HTML", () => {
    const html = renderToStaticMarkup(<Markdown source={"## Start\n\n<script>alert(1)</script>\n\nSee [keys](provider-keys.md) and [x](javascript:alert(1)).\n\n```bash\nscripts/stack.sh up\n```\n\n| a | b |\n| - | - |\n| 1 | 2 |\n"} />);
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("javascript:");
    expect(html).toContain('id="start"');
    expect(html).toContain('href="/setup?doc=provider-keys"');
    expect(html).toContain("scripts/stack.sh up");
    expect(html).toContain("<table");
  });

  it.skipIf(!HAVE_RUNBOOKS)("renders every runbook", () => {
    for (const d of SETUP_DOCS) {
      const html = renderToStaticMarkup(<Markdown source={readFileSync(`${RUNBOOKS}${d.id}.md`, "utf8")} />);
      expect(html.length, d.id).toBeGreaterThan(500);
    }
  });
});
