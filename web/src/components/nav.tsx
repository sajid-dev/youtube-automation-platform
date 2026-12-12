"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Icon, type IconName } from "@/components/icons";
import { m } from "@/components/motion";
import { TONE, type Tone } from "@/components/ui/tone";
import { useViewer } from "@/components/viewer";

// adminOnly: shown to the Operator (the admin) only (FR-1719).
export type NavItem = { href: string; label: string; built: boolean; icon: IconName; tone: Tone; group: string; adminOnly?: boolean };

// The one list of sections, grouped in the sidebar. An item appears only once its page exists, so the
// navigation never links to a 404. Flip `built` in the task that adds the page.
export const NAV_ITEMS: readonly NavItem[] = [
  { href: "/", label: "Overview", built: true, icon: "overview", tone: "blue", group: "Production" },
  { href: "/review", label: "Review", built: true, icon: "review", tone: "purple", group: "Production" },
  { href: "/stories", label: "Stories", built: true, icon: "stories", tone: "teal", group: "Production" },
  { href: "/videos", label: "Videos", built: true, icon: "videos", tone: "red", group: "Production" },
  { href: "/monitor", label: "Monitor", built: true, icon: "monitor", tone: "amber", group: "Production" },
  { href: "/channels", label: "Channels", built: true, icon: "channels", tone: "pink", group: "Content" },
  { href: "/niches", label: "Niches", built: true, icon: "niches", tone: "green", group: "Content" },
  { href: "/topics", label: "Topics", built: true, icon: "topics", tone: "teal", group: "Content" },
  { href: "/trends", label: "Trends", built: true, icon: "trends", tone: "blue", group: "Insights" },
  { href: "/usage", label: "Model usage", built: true, icon: "usage", tone: "purple", group: "Insights" },
  { href: "/events", label: "Events", built: true, icon: "events", tone: "amber", group: "Insights" },
  { href: "/setup", label: "Setup", built: true, icon: "setup", tone: "green", group: "System" },
  { href: "/operations", label: "Operations", built: true, icon: "operations", tone: "purple", group: "System" },
  { href: "/settings", label: "Settings", built: true, icon: "settings", tone: "teal", group: "System" },
  { href: "/users", label: "Users", built: true, icon: "user", tone: "pink", group: "System", adminOnly: true },
  // Every signed-in account's own details (FR-1721).
  { href: "/profile", label: "Profile", built: true, icon: "profile", tone: "blue", group: "Account" },
];

export function visibleNavItems(items: readonly NavItem[] = NAV_ITEMS, admin = true): NavItem[] {
  return items.filter((item) => item.built && (admin || !item.adminOnly));
}

export function isCurrent(href: string, pathname: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function Nav() {
  const pathname = usePathname() ?? "/";
  const items = visibleNavItems(NAV_ITEMS, useViewer()?.admin ?? false);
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
                    className={`relative flex h-9 items-center gap-2.5 whitespace-nowrap rounded-md px-3 text-sm font-medium no-underline transition-colors hover:bg-accent hover:no-underline ${
                      current ? "text-accent-foreground" : "text-muted-foreground hover:text-foreground"}`}>
                    {current ? <m.span layoutId="nav-active" className="absolute inset-0 rounded-md bg-accent" transition={{ type: "spring", stiffness: 520, damping: 40 }} /> : null}
                    <span className={`relative flex size-6 items-center justify-center rounded-md ${TONE[item.tone]}`}><Icon name={item.icon} size={14} /></span>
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
