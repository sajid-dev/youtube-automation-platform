"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { setLocalSetting, useLocalSetting } from "@/lib/local-setting";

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
    <div className="auto-refresh">
      <span className={on ? "live-dot on" : "live-dot"} aria-hidden="true" />
      <span className="muted">{on ? `Refreshes every ${seconds} s` : "Auto-refresh paused"}{updated ? ` · updated ${updated}` : ""}</span>
      <button type="button" className="ghost small" onClick={() => setLocalSetting("autoRefresh", on ? "off" : "on")} aria-pressed={!on}>
        {on ? "Pause" : "Resume"}
      </button>
    </div>
  );
}
