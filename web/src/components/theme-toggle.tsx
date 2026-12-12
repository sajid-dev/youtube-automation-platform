"use client";

import { useEffect } from "react";

import { Icon } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { setLocalSetting, useLocalSetting } from "@/lib/local-setting";
import { cn } from "@/lib/utils";

type Theme = "system" | "light" | "dark";
const NEXT: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
const LABEL: Record<Theme, string> = { system: "System theme", light: "Light theme", dark: "Dark theme" };

// The theme lives in this browser only (localStorage); "system" follows prefers-color-scheme.
export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const saved = useLocalSetting("theme", "system");
  const theme: Theme = saved === "light" || saved === "dark" ? saved : "system";
  useEffect(() => {
    if (theme === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
  }, [theme]);
  const next = NEXT[theme];
  return (
    <Button variant="ghost" size={compact ? "icon" : "default"}
      className={cn(!compact && "w-full justify-start gap-3 px-3 font-medium text-muted-foreground hover:text-foreground")}
      onClick={() => setLocalSetting("theme", next === "system" ? null : next)}
      aria-label={`${LABEL[theme]}; switch to ${LABEL[next].toLowerCase()}`}>
      <Icon name={theme === "system" ? "system" : theme === "light" ? "sun" : "moon"} />
      {compact ? null : <span>{LABEL[theme]}</span>}
    </Button>
  );
}
