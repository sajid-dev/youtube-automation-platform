"use client";

import { Fragment, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/** group: a heading in the tab list, shown above the first tab of each group. */
export type SettingsTab = { id: string; title: string; content: ReactNode; group?: string };

/**
 * The settings sections as tabs: a list beside (or, on small screens, above) the one section shown.
 * Every section is in the page, the others hidden, so switching is instant and keeps unsaved fields.
 * The open tab is kept in ?section= so a reload or a shared link opens it again.
 */
export function SettingsTabs({ tabs, initial }: { tabs: SettingsTab[]; initial: string }) {
  const [active, setActive] = useState(tabs.some((t) => t.id === initial) ? initial : tabs[0]?.id);
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  function select(id: string, focus = false) {
    setActive(id);
    if (focus) refs.current[id]?.focus();
    const url = new URL(window.location.href);
    url.searchParams.set("section", id);
    window.history.replaceState(null, "", url);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const i = tabs.findIndex((t) => t.id === active);
    const next = { ArrowDown: i + 1, ArrowRight: i + 1, ArrowUp: i - 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
    const tab = next === undefined ? undefined : tabs[(next + tabs.length) % tabs.length];
    if (tab === undefined) return;
    e.preventDefault();
    select(tab.id, true);
  }

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-8">
      <div role="tablist" aria-label="Settings sections" aria-orientation="vertical" onKeyDown={onKeyDown}
        className="scroll-row -mx-1 flex gap-1 overflow-x-auto px-1 lg:sticky lg:top-20 lg:mx-0 lg:flex-col lg:self-start lg:overflow-visible lg:px-0">
        {tabs.map((t, i) => {
          const current = t.id === active;
          const heading = t.group && t.group !== tabs[i - 1]?.group ? t.group : null;
          return (
            <Fragment key={t.id}>
              {heading ? (
                <span role="presentation" className={cn("hidden px-3 pb-1 text-xs font-medium text-muted-foreground lg:block", i > 0 && "pt-4")}>{heading}</span>
              ) : null}
              <button type="button" role="tab" id={`tab-${t.id}`} aria-controls={`panel-${t.id}`}
                aria-selected={current} tabIndex={current ? 0 : -1} ref={(el) => { refs.current[t.id] = el; }}
                onClick={() => select(t.id)}
                className={cn("shrink-0 whitespace-nowrap rounded-md px-3 py-1.5 text-left text-sm font-medium transition-colors lg:whitespace-normal lg:break-words",
                  current ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-accent/60 hover:text-foreground")}>
                {t.title}
              </button>
            </Fragment>
          );
        })}
      </div>

      <div className="min-w-0" data-testid="settings">
        {tabs.map((t) => (
          <div key={t.id} role="tabpanel" id={`panel-${t.id}`} aria-labelledby={`tab-${t.id}`} hidden={t.id !== active}>
            {t.content}
          </div>
        ))}
      </div>
    </div>
  );
}
