import type { Metadata } from "next";
import Link from "next/link";

import { Brand } from "@/components/brand";
import { safeNextPath } from "@/lib/redirect";

import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const next = safeNextPath((await searchParams).next);
  return (
    <section aria-labelledby="login-title" className="flex w-full max-w-sm flex-col gap-6 rounded-xl border bg-card p-8 shadow-sm">
      <div className="-mx-3"><Brand /></div>
      <div className="flex flex-col gap-1">
        <h1 id="login-title" className="text-xl font-semibold tracking-tight">Sign in</h1>
        <p className="text-muted-foreground">Sign in with your account, or the Operator&apos;s.</p>
      </div>
      <LoginForm next={next} />
      <p className="text-sm text-muted-foreground">
        No account yet? <Link href="/signup" data-testid="signup-link">Sign up</Link> for view-only access.
      </p>
    </section>
  );
}
