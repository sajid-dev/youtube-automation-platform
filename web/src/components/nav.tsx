"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Icon, type IconName } from "@/components/icons";
import { m } from "@/components/motion";

export type NavItem = { href: string; label: string; built: boolean; icon: IconName; group: string };

// The one list of sections, grouped in the sidebar. An item appears only once its page exists, so the
// navigation never links to a 404. Flip `built` in the task that adds the page.
export const NAV_ITEMS: readonly NavItem[] = [
  { href: "/", label: "Overview", built: true, icon: "overview", group: "Production" },
  { href: "/review", label: "Review", built: true, icon: "review", group: "Production" },
  { href: "/videos", label: "Videos", built: true, icon: "videos", group: "Production" },
  { href: "/monitor", label: "Monitor", built: true, icon: "monitor", group: "Production" },
  { href: "/channels", label: "Channels", built: true, icon: "channels", group: "Content" },
  { href: "/niches", label: "Niches", built: true, icon: "niches", group: "Content" },
  { href: "/topics", label: "Topics", built: true, icon: "topics", group: "Content" },
  { href: "/trends", label: "Trends", built: true, icon: "trends", group: "Insights" },
  { href: "/events", label: "Events", built: true, icon: "events", group: "Insights" },
  { href: "/operations", label: "Operations", built: true, icon: "operations", group: "System" },
  { href: "/settings", label: "Settings", built: true, icon: "settings", group: "System" },
];

export function visibleNavItems(items: readonly NavItem[] = NAV_ITEMS): NavItem[] {
  return items.filter((item) => item.built);
}

export function isCurrent(href: string, pathname: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function Nav() {
  const pathname = usePathname() ?? "/";
  const items = visibleNavItems();
  const groups = [...new Set(items.map((i) => i.group))];
  return (
    <nav aria-label="Main" className="scroll-row -mx-1 flex gap-1 overflow-x-auto px-1 lg:mx-0 lg:flex-col lg:gap-5 lg:overflow-visible lg:px-0">
      {groups.map((group) => (
        <div key={group} className="flex flex-col gap-1">
          <p className="hidden px-3 text-xs font-medium text-muted-foreground lg:block">{group}</p>
          <ul className="flex gap-1 lg:flex-col lg:gap-0.5">
            {items.filter((i) => i.group === group).map((item) => {
              const current = isCurrent(item.href, pathname);
              return (
                <li key={item.href}>
                  <Link href={item.href} aria-current={current ? "page" : undefined}
                    className={`relative flex h-9 items-center gap-3 whitespace-nowrap rounded-md px-3 text-sm font-medium no-underline transition-colors hover:bg-accent hover:no-underline ${
                      current ? "text-accent-foreground" : "text-muted-foreground hover:text-foreground"}`}>
                    {current ? <m.span layoutId="nav-active" className="absolute inset-0 rounded-md bg-accent" transition={{ type: "spring", stiffness: 520, damping: 40 }} /> : null}
                    <span className="relative flex"><Icon name={item.icon} /></span>
                    <span className="relative">{item.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}
