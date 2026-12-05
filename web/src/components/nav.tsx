"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export type NavItem = { href: string; label: string; built: boolean };

// The one list of sections. An item appears only once its page exists, so the navigation never
// links to a 404. Flip `built` in the task that adds the page.
export const NAV_ITEMS: readonly NavItem[] = [
  { href: "/", label: "Overview", built: true },
  { href: "/review", label: "Review", built: true },
  { href: "/channels", label: "Channels", built: true },
  { href: "/niches", label: "Niches", built: true },
  { href: "/topics", label: "Topics", built: true },
  { href: "/videos", label: "Videos", built: true },
  { href: "/monitor", label: "Monitor", built: true },
  { href: "/settings", label: "Settings", built: false },
];

export function visibleNavItems(items: readonly NavItem[] = NAV_ITEMS): NavItem[] {
  return items.filter((item) => item.built);
}

export function isCurrent(href: string, pathname: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function Nav() {
  const pathname = usePathname() ?? "/";
  return (
    <nav aria-label="Main" className="nav">
      <ul>
        {visibleNavItems().map((item) => (
          <li key={item.href}>
            <Link href={item.href} aria-current={isCurrent(item.href, pathname) ? "page" : undefined}>
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
