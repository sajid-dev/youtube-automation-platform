"use client";

import { useState } from "react";

import { Icon } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function SignOut({ compact = false }: { compact?: boolean }) {
  const [busy, setBusy] = useState(false);
  async function signOut() {
    setBusy(true);
    await fetch("/api/logout", { method: "POST" }).catch(() => undefined);
    // A full page load on purpose: it drops the client router cache, so no page rendered for the
    // signed-in session stays in memory after signing out.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/login");
  }
  return (
    <Button variant="ghost" size={compact ? "icon" : "default"} onClick={signOut} disabled={busy}
      aria-label={compact ? "Sign out" : undefined}
      className={cn(!compact && "w-full justify-start gap-3 px-3 font-medium text-muted-foreground hover:text-foreground")}>
      <Icon name="logout" />
      {compact ? null : <span>Sign out</span>}
    </Button>
  );
}
