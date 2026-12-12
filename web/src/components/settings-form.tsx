"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { useCan } from "@/components/viewer";
import { cn } from "@/lib/utils";

export type SettingsField = {
  name: string; label: string; type: "text" | "number" | "json" | "bool" | "select"; options?: string[];
  optional?: boolean; placeholder?: string;
};

// One change through POST /api/settings (forwarded to n8n ui-settings). n8n validates against the
// database and answers with the refusal or warnings, shown as they come. No field takes a key or token.
// layout "inline" keeps the fields and the button on one wrapping line (a settings row); "grid" lays several
// fields out in columns, a JSON field on a line of its own, with the button below (a provider configuration).
export function SettingsForm({ kind, fields, initial = {}, fixed = {}, submitLabel = "Save", testId, layout = "inline", nest }: {
  kind: "settings" | "channel_allocation" | "channel_voice" | "provider_config" | "provider_pricing" | "provider_quota";
  fields: SettingsField[]; initial?: Record<string, unknown>; fixed?: Record<string, unknown>; submitLabel?: string;
  testId: string; layout?: "inline" | "grid";
  /** The fields are the parts of one value of this name; empty parts are left out, all empty sends null. */
  nest?: string;
}) {
  const router = useRouter();
  const asText = (f: SettingsField) => {
    const v = initial[f.name];
    if (v === undefined || v === null) return f.type === "bool" ? "false" : f.type === "select" ? f.options?.[0] ?? "" : "";
    return f.type === "json" ? JSON.stringify(v) : String(v);
  };
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.name, asText(f)])));
  const [busy, setBusy] = useState(false);
  // Without edit_settings (FR-1719) the values show read only and there is no Save button.
  const allowed = useCan("edit_settings");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  function changes(): Record<string, unknown> | string {
    const out: Record<string, unknown> = { ...fixed };
    for (const f of fields) {
      const raw = (values[f.name] ?? "").trim();
      if (raw === "") {
        if (!f.optional) return `${f.label} is empty.`;
        out[f.name] = null;
      } else if (f.type === "number") {
        if (!Number.isFinite(Number(raw))) return `${f.label} must be a number.`;
        out[f.name] = Number(raw);
      } else if (f.type === "bool") {
        out[f.name] = raw === "true";
      } else if (f.type === "json") {
        try {
          out[f.name] = JSON.parse(raw);
        } catch {
          return `${f.label} is not valid JSON.`;
        }
      } else {
        out[f.name] = raw;
      }
    }
    if (!nest) return out;
    const parts = Object.fromEntries(fields.map((x) => [x.name, out[x.name]] as const).filter(([, v]) => v !== null));
    return { ...fixed, [nest]: Object.keys(parts).length ? parts : null };
  }

  async function save() {
    const body = changes();
    if (typeof body === "string") {
      setMessage({ ok: false, text: body });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, changes: body }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string; warnings?: string[] };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: ok ? ["Saved.", ...(data.warnings ?? [])].join(" ") : data.message ?? `Failed (${res.status}).` });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }));
  // One field (a settings row) gets room for its value; several fields (a provider row) stay compact.
  const single = fields.length === 1;
  const width = (f: SettingsField) => single
    ? { text: "flex-1 sm:max-w-72", json: "flex-1 sm:max-w-96", number: "w-32", bool: "w-32", select: "w-40" }[f.type]
    : { text: "w-36", json: "w-52", number: "w-24", bool: "w-24", select: "w-36" }[f.type];
  const grid = layout === "grid";
  const control = (f: SettingsField) => f.type === "bool" || f.type === "select" ? (
    <NativeSelect className={grid ? undefined : "h-8 [&_select]:h-8"} disabled={!allowed} value={values[f.name]} onChange={(e) => set(f.name, e.target.value)}>
      {(f.type === "bool" ? ["true", "false"] : f.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
    </NativeSelect>
  ) : (
    <Input className={cn(!grid && "h-8", f.type === "json" && "font-mono text-xs md:text-xs")} inputMode={f.type === "number" ? "decimal" : undefined}
      readOnly={!allowed} value={values[f.name]} placeholder={f.placeholder} autoComplete="off" onChange={(e) => set(f.name, e.target.value)} />
  );
  const button = allowed ? <Button size="sm" onClick={save} disabled={busy}>{busy ? "Saving…" : submitLabel}</Button> : null;
  const status = message ? <span role="status" className={cn("self-center text-sm", message.ok ? "text-success" : "text-destructive")}>{message.text}</span> : null;
  if (grid) {
    return (
      <div className="@container flex flex-col gap-3" data-testid={testId}>
        <div className="grid grid-cols-2 gap-3 @lg:grid-cols-4">
          {fields.map((f) => (
            <label key={f.name} className={cn("flex min-w-0 flex-col gap-1.5", f.type === "json" && "col-span-full")}>
              <span className="text-xs font-medium text-muted-foreground">{f.label}</span>
              {control(f)}
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3">{button}{status}</div>
      </div>
    );
  }
  return (
    <span className={cn("flex items-end gap-2", single ? "flex-wrap sm:flex-nowrap" : "flex-wrap")} data-testid={testId}>
      {fields.map((f) => (
        <label key={f.name} className={cn("flex min-w-0 flex-col gap-1", width(f))}>
          <span className={single ? "sr-only" : "text-xs font-medium text-muted-foreground"}>{f.label}</span>
          {control(f)}
        </label>
      ))}
      {button}
      {status}
    </span>
  );
}
