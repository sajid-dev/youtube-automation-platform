"use client";

import { useState, type FormEvent } from "react";

import { AnimatePresence, FADE, m } from "@/components/motion";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function LoginForm({ next }: { next: string }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
      });
      if (res.status === 204) {
        window.location.assign(next);
        return;
      }
      const body = (await res.json().catch(() => null)) as { message?: string } | null;
      setError(body?.message ?? "Sign-in failed.");
    } catch {
      setError("The web application did not answer. Is the stack running?");
    }
    setBusy(false);
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4" aria-describedby={error ? "login-error" : undefined} noValidate={false}>
      <div className="flex flex-col gap-2">
        <label htmlFor="username" className="text-sm font-medium">Username</label>
        <Input id="username" name="username" type="text" autoComplete="username" autoCapitalize="none" spellCheck={false}
          required maxLength={64} autoFocus aria-invalid={error ? true : undefined} />
      </div>
      <div className="flex flex-col gap-2">
        <label htmlFor="password" className="text-sm font-medium">Password</label>
        <div className="relative flex items-center">
          <Input id="password" className="pr-16" name="password" type={show ? "text" : "password"} autoComplete="current-password" required
            maxLength={1024} aria-invalid={error ? true : undefined} />
          <Button variant="ghost" size="xs" className="absolute right-1.5" onClick={() => setShow((s) => !s)} aria-pressed={show}
            aria-controls="password">{show ? "Hide" : "Show"}</Button>
        </div>
      </div>
      <AnimatePresence initial={false}>
        {error ? (
          <m.p key={error} id="login-error" role="alert" className="text-sm text-destructive"
            initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={FADE}>
            {error}
          </m.p>
        ) : null}
      </AnimatePresence>
      <m.button type="submit" className={buttonVariants({ className: "mt-1 w-full" })} disabled={busy} whileTap={{ scale: 0.98 }}>
        {busy ? "Signing in…" : "Sign in"}
      </m.button>
    </form>
  );
}
