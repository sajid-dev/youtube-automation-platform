"use client";

import { useState, type FormEvent } from "react";

import { AnimatePresence, FADE, m } from "@/components/motion";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function SignUpForm({ minPassword }: { minPassword: number }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    if (password !== String(form.get("confirm") ?? "")) {
      setError("The two passwords differ.");
      return;
    }
    setBusy(true);
    try {
      const res = await fetch("/api/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: form.get("username"), display_name: form.get("display_name"), password }),
      });
      if (res.status === 201) {
        // A full page load on purpose: the layout re-reads the new session and shows the account.
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
        window.location.assign("/");
        return;
      }
      const body = (await res.json().catch(() => null)) as { message?: string } | null;
      setError(body?.message ?? `Sign-up failed (${res.status}).`);
    } catch {
      setError("The web application did not answer. Is the stack running?");
    }
    setBusy(false);
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4" aria-describedby={error ? "signup-error" : undefined}>
      <div className="flex flex-col gap-2">
        <label htmlFor="display_name" className="text-sm font-medium">Your name</label>
        <Input id="display_name" name="display_name" type="text" autoComplete="name" required maxLength={64} autoFocus />
      </div>
      <div className="flex flex-col gap-2">
        <label htmlFor="username" className="text-sm font-medium">Username</label>
        <Input id="username" name="username" type="text" autoComplete="username" autoCapitalize="none" spellCheck={false}
          required minLength={3} maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9._\-]{2,31}" aria-describedby="username-hint" />
        <p id="username-hint" className="text-xs text-muted-foreground">3 to 32 letters, digits, dots, dashes or underscores.</p>
      </div>
      <div className="flex flex-col gap-2">
        <label htmlFor="password" className="text-sm font-medium">Password</label>
        <Input id="password" name="password" type="password" autoComplete="new-password" required minLength={minPassword} maxLength={1024}
          aria-describedby="password-hint" />
        <p id="password-hint" className="text-xs text-muted-foreground">At least {minPassword} characters.</p>
      </div>
      <div className="flex flex-col gap-2">
        <label htmlFor="confirm" className="text-sm font-medium">Repeat the password</label>
        <Input id="confirm" name="confirm" type="password" autoComplete="new-password" required minLength={minPassword} maxLength={1024} />
      </div>
      <AnimatePresence initial={false}>
        {error ? (
          <m.p key={error} id="signup-error" role="alert" className="text-sm text-destructive"
            initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={FADE}>
            {error}
          </m.p>
        ) : null}
      </AnimatePresence>
      <m.button type="submit" className={buttonVariants({ className: "mt-1 w-full" })} disabled={busy} whileTap={{ scale: 0.98 }}>
        {busy ? "Creating the account…" : "Create account"}
      </m.button>
    </form>
  );
}
