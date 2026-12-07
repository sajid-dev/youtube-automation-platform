"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { isCurrent, visibleNavItems } from "@/components/nav";
import { ThemeToggle } from "@/components/theme-toggle";

/** The inset panel's header: where you are (group / section / detail) and the theme switch. */
export function TopBar() {
  const pathname = usePathname() ?? "/";
  const item = visibleNavItems().find((i) => isCurrent(i.href, pathname));
  const detail = item !== undefined && pathname !== item.href;
  return (
    <header className="sticky top-0 z-20 hidden h-14 shrink-0 items-center justify-between gap-4 border-b bg-background/85 px-6 backdrop-blur lg:flex">
      <nav aria-label="Breadcrumb">
        <ol className="flex items-center gap-2 text-sm text-muted-foreground">
          {item ? <li>{item.group}</li> : null}
          {item ? (
            <li className="flex items-center gap-2">
              <span aria-hidden="true" className="text-border">/</span>
              {detail ? <Link href={item.href} className="text-muted-foreground hover:text-foreground">{item.label}</Link>
                : <span aria-current="page" className="font-medium text-foreground">{item.label}</span>}
            </li>
          ) : null}
          {detail ? (
            <li className="flex items-center gap-2">
              <span aria-hidden="true" className="text-border">/</span>
              <span aria-current="page" className="font-medium text-foreground">Details</span>
            </li>
          ) : null}
        </ol>
      </nav>
      <ThemeToggle compact />
    </header>
  );
}
