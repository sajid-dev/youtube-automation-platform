import type { Metadata } from "next";

import { safeNextPath } from "@/lib/redirect";

import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const next = safeNextPath((await searchParams).next);
  return (
    <section aria-labelledby="login-title" className="login-card">
      <div className="brand"><span className="brand-mark" aria-hidden="true" />YouTube Automation</div>
      <h1 id="login-title">Sign in</h1>
      <p className="muted">Operator access to this installation.</p>
      <LoginForm next={next} />
    </section>
  );
}
