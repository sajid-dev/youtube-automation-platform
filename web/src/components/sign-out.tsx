"use client";

import { useState } from "react";

export function SignOut() {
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
    <button type="button" className="secondary" onClick={signOut} disabled={busy}>
      Sign out
    </button>
  );
}
