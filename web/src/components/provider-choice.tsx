"use client";

import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";
import { useCan } from "@/components/viewer";
import { type ChoiceRow, choiceChange, choiceLabel, choiceStart } from "@/lib/provider-choice";
import { cn } from "@/lib/utils";

// "Provider in use" for one capability: a list of the configured providers and models, Use, and below it the settings
// of the selected one only. Saving goes through POST /api/settings (n8n ui-settings) like every other change; the
// database turns the previous one off.
export function ProviderChoice({ capability, title, options, inUse, panels }: {
  capability: string; title: string; options: ChoiceRow[]; inUse?: ChoiceRow; panels: Record<number, ReactNode>;
}) {
  const router = useRouter();
  const allowed = useCan("edit_settings");
  const [chosen, setChosen] = useState<string>(String(choiceStart(options, inUse) ?? ""));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function use() {
    const row = options.find((o) => String(o.id) === chosen);
    if (!row) return;
    const change = choiceChange(row);
    if ("refuse" in change) {
      setMessage({ ok: false, text: change.refuse });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: "provider_config", changes: change.changes }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: ok ? `${choiceLabel(row)} is now in use.` : data.message ?? `Failed (${res.status}).` });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col rounded-xl border bg-card shadow-xs" data-testid={`provider-choice-${capability}`}>
      <div className="flex flex-col gap-2 px-5 py-4">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <span className="text-sm font-medium">{title}: provider in use</span>
          <span className="text-xs text-muted-foreground">{inUse ? choiceLabel(inUse) : "none"} · all channels</span>
        </div>
        {options.length === 0 ? <p className="text-sm text-muted-foreground">No provider configured.</p> : (
          <div className="flex flex-wrap items-center gap-2">
            <NativeSelect className="sm:max-w-md" aria-label={`${title} provider`} disabled={busy} value={chosen}
              onChange={(e) => { setChosen(e.target.value); setMessage(null); }}>
              {options.map((o) => <option key={o.id} value={String(o.id)}>{choiceLabel(o)}{o.id === inUse?.id ? " (in use)" : ""}</option>)}
            </NativeSelect>
            {allowed ? <Button size="sm" onClick={use} disabled={busy || chosen === String(inUse?.id ?? "")}>{busy ? "Saving…" : "Use"}</Button> : null}
          </div>
        )}
        {message ? <span role="status" className={cn("text-sm", message.ok ? "text-success" : "text-destructive")}>{message.text}</span> : null}
        <p className="text-xs text-muted-foreground">
          The settings below belong to the provider selected here. Its price (Prices tab) is needed before it can make anything.
        </p>
      </div>
      {/* Every panel stays in the page, so switching keeps unsaved fields. */}
      {options.map((o) => <div key={o.id} className="border-t" hidden={String(o.id) !== chosen}>{panels[o.id]}</div>)}
    </div>
  );
}
