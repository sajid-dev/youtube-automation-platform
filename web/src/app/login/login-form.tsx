"use client";

import { useState, type FormEvent } from "react";

export function LoginForm({ next }: { next: string }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const password = new FormData(event.currentTarget).get("password");
    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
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
    <form onSubmit={onSubmit} className="stack" aria-describedby={error ? "login-error" : undefined}>
      <label htmlFor="password">Operator password</label>
      <input id="password" name="password" type="password" autoComplete="current-password" required autoFocus />
      {error ? (
        <p id="login-error" role="alert" className="error-text">
          {error}
        </p>
      ) : null}
      <button type="submit" disabled={busy}>
        {busy ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
