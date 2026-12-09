import { renderToStaticMarkup } from "react-dom/server";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

let pathname = "/";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));
vi.mock("@/components/motion", () => ({ m: { span: (p: { className?: string }) => <span className={p.className} /> } }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

const { Nav, NAV_ITEMS, isCurrent, visibleNavItems } = await import("@/components/nav");
const { ViewerProvider } = await import("@/components/viewer");

describe("navigation", () => {
  it("lists every section in the agreed order", () => {
    expect(NAV_ITEMS.map((i) => i.label)).toEqual([
      "Overview", "Review", "Stories", "Videos", "Monitor", "Channels", "Niches", "Topics", "Trends", "Model usage", "Events", "Setup", "Operations", "Settings", "Users", "Profile",
    ]);
  });

  it("links only to built pages, and to Users only for the Operator", () => {
    const html = renderToStaticMarkup(<Nav />);
    for (const item of NAV_ITEMS) {
      expect(html.includes(`href="${item.href}"`)).toBe(item.built && !item.adminOnly);
    }
    expect(visibleNavItems().every((i) => i.built)).toBe(true);
    const admin = { sub: "operator", id: null, username: "op", displayName: "op", admin: true, permissions: [] };
    expect(renderToStaticMarkup(<ViewerProvider viewer={admin}><Nav /></ViewerProvider>)).toContain('href="/users"');
    expect(visibleNavItems(NAV_ITEMS, false).some((i) => i.href === "/users")).toBe(false);
  });

  it("is a labelled navigation landmark and marks the current page", () => {
    pathname = "/";
    const html = renderToStaticMarkup(<Nav />);
    expect(html).toContain('<nav aria-label="Main"');
    expect(html).toContain('aria-current="page"');
  });

  it("matches section prefixes but not the root for sub-pages", () => {
    expect(isCurrent("/", "/")).toBe(true);
    expect(isCurrent("/", "/videos")).toBe(false);
    expect(isCurrent("/videos", "/videos/42")).toBe(true);
    expect(isCurrent("/videos", "/videosx")).toBe(false);
  });
});
