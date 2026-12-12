"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";

import { StatusMessage } from "@/components/motion";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, NativeSelect } from "@/components/ui/input";

export type ProfileValues = {
  display_name: string | null; first_name: string | null; last_name: string | null; date_of_birth: string | null;
  phone: string | null; address_line1: string | null; address_line2: string | null; city: string | null;
  region: string | null; postal_code: string | null; country: string | null;
};

const FIELDS = ["display_name", "first_name", "last_name", "date_of_birth", "phone", "address_line1", "address_line2",
  "city", "region", "postal_code", "country"] as const;

function Field({ label, hint, children, wide = false }: { label: string; hint?: string; children: ReactNode; wide?: boolean }) {
  return (
    <label className={`flex flex-col gap-1.5 text-sm ${wide ? "sm:col-span-2" : ""}`}>
      <span className="font-medium">{label}</span>
      {children}
      {hint ? <span className="text-xs text-muted-foreground">{hint}</span> : null}
    </label>
  );
}

// The signed-in account's own details (FR-1721), saved through POST /api/profile (n8n ui-users kind profile).
// The username is shown read only: it cannot be changed. n8n and the database check every field again.
export function ProfileForm({ username, admin, initial, countries, today }: {
  username: string; admin: boolean; initial: ProfileValues; countries: { code: string; name: string }[]; today: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = Object.fromEntries(FIELDS.map((f) => [f, String(form.get(f) ?? "").trim()]));
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string; changed?: string[] };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: ok ? (data.changed?.length ? "Profile saved." : "Nothing changed.") : data.message ?? `Failed (${res.status}).` });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  const v = (f: keyof ProfileValues) => initial[f] ?? "";
  return (
    <form onSubmit={submit} className="flex flex-col gap-6" data-testid="profile-form">
      <fieldset disabled={busy} className="flex flex-col gap-6">
        <Card role="group" aria-label="Name and contact" className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2">
          <Field label="Username" hint="Your sign-in name. It cannot be changed.">
            <Input value={username} readOnly disabled aria-readonly="true" data-testid="profile-username" />
          </Field>
          <Field label="Display name" hint={admin ? "Shown for you in the logs. Empty: your first and last name, or the reviewer name from Settings." : "Shown for you in the logs and the sidebar."}>
            <Input name="display_name" defaultValue={v("display_name")} maxLength={64} required={!admin} autoComplete="nickname" />
          </Field>
          <Field label="First name"><Input name="first_name" defaultValue={v("first_name")} maxLength={64} autoComplete="given-name" /></Field>
          <Field label="Last name"><Input name="last_name" defaultValue={v("last_name")} maxLength={64} autoComplete="family-name" /></Field>
          <Field label="Date of birth">
            <Input type="date" name="date_of_birth" defaultValue={v("date_of_birth")} min="1900-01-01" max={today} autoComplete="bday" />
          </Field>
          <Field label="Phone" hint="Digits, spaces, dashes or brackets; may start with +.">
            <Input type="tel" name="phone" defaultValue={v("phone")} maxLength={24} autoComplete="tel" />
          </Field>
        </Card>
        <Card role="group" aria-label="Address" className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2">
          <Field label="Street address" wide><Input name="address_line1" defaultValue={v("address_line1")} maxLength={100} autoComplete="address-line1" /></Field>
          <Field label="Address line 2" hint="Apartment, suite, building (optional)." wide>
            <Input name="address_line2" defaultValue={v("address_line2")} maxLength={100} autoComplete="address-line2" />
          </Field>
          <Field label="City"><Input name="city" defaultValue={v("city")} maxLength={64} autoComplete="address-level2" /></Field>
          <Field label="State, province or region"><Input name="region" defaultValue={v("region")} maxLength={64} autoComplete="address-level1" /></Field>
          <Field label="Postal code"><Input name="postal_code" defaultValue={v("postal_code")} maxLength={12} autoComplete="postal-code" /></Field>
          <Field label="Country">
            <NativeSelect name="country" defaultValue={v("country")} autoComplete="country">
              <option value="">—</option>
              {countries.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </NativeSelect>
          </Field>
        </Card>
      </fieldset>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={busy} data-testid="save-profile">Save profile</Button>
        <StatusMessage message={message} />
      </div>
    </form>
  );
}
