"use client";

import { useState, type ReactNode } from "react";

// A command or code sample from a runbook with a Copy button, so commands reach the terminal unchanged.
export function CodeBlock({ text, children }: { text: string; children: ReactNode }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="group relative">
      <pre className="overflow-x-auto rounded-lg border bg-muted p-3 pr-16 font-mono text-[0.8125rem] leading-relaxed [&>code]:bg-transparent [&>code]:p-0">
        {children}
      </pre>
      <button type="button" onClick={copy}
        className="absolute top-2 right-2 rounded-md border bg-background px-2 py-0.5 text-xs text-muted-foreground opacity-80 transition hover:text-foreground group-hover:opacity-100">
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}
