"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { setLocalSetting, useLocalSetting } from "@/lib/local-setting";
import { cn } from "@/lib/utils";

// Re-reads the page from the server every `seconds` while the tab is visible (FR-1716). The Operator can
// pause it; the choice is remembered in this browser.
export function AutoRefresh({ seconds = 20 }: { seconds?: number }) {
  const router = useRouter();
  const on = useLocalSetting("autoRefresh", "on") !== "off";
  const [updated, setUpdated] = useState<string | null>(null);
  useEffect(() => {
    if (!on) return;
    const id = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      router.refresh();
      setUpdated(new Date().toLocaleTimeString());
    }, seconds * 1000);
    return () => window.clearInterval(id);
  }, [on, seconds, router]);
  return (
    <div className="flex h-9 items-center gap-2 text-sm text-muted-foreground">
      <span className={cn("size-2 rounded-full", on ? "bg-success" : "bg-input")} aria-hidden="true" />
      <span>{on ? `Refreshes every ${seconds} s` : "Auto-refresh paused"}{updated ? ` · updated ${updated}` : ""}</span>
      <Button variant="outline" size="sm" onClick={() => setLocalSetting("autoRefresh", on ? "off" : "on")} aria-pressed={!on}>
        {on ? "Pause" : "Resume"}
      </Button>
    </div>
  );
}
