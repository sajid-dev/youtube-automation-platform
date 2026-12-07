import type { Metadata } from "next";
import Link from "next/link";

import { Brand } from "@/components/brand";
import { MIN_PASSWORD_LENGTH } from "@/server/password";

import { SignUpForm } from "./signup-form";

export const metadata: Metadata = { title: "Sign up" };

// Sign-up (FR-1719): anyone who can reach the web application may create an account. It starts as a viewer:
// every page, read only. The Operator grants permissions task by task on the Users page.
export default function SignUpPage() {
  return (
    <section aria-labelledby="signup-title" className="flex w-full max-w-sm flex-col gap-6 rounded-xl border bg-card p-8 shadow-sm">
      <div className="-mx-3"><Brand /></div>
      <div className="flex flex-col gap-1">
        <h1 id="signup-title" className="text-xl font-semibold tracking-tight">Create an account</h1>
        <p className="text-muted-foreground">
          New accounts have view-only access: every page, but nothing that changes data, starts an AI run or costs money.
          The Operator can grant more.
        </p>
      </div>
      <SignUpForm minPassword={MIN_PASSWORD_LENGTH} />
      <p className="text-sm text-muted-foreground">Have an account? <Link href="/login">Sign in</Link></p>
    </section>
  );
}
