"use client";

import { useSearchParams } from "next/navigation";
import { type ReactNode, useState } from "react";

import { Input, NativeSelect } from "@/components/ui/input";

// The filter form, drawn afresh whenever the query string changes: fields only take their initial values
// when drawn, so without this Clear (a link to the bare page) would leave the old choices in the fields.
export function FilterForm({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  const sp = useSearchParams();
  return <form key={sp.toString()} className={className} method="get" role="search" aria-label={label}>{children}</form>;
}

// A Period dropdown (any time, the presets, or a custom range); the From / To date and time fields are
// shown only for a custom range.
export function PeriodField({ presets, initial, from, to }: {
  presets: { value: string; label: string }[]; initial: string; from?: string; to?: string;
}) {
  const [value, setValue] = useState(initial);
  const field = "flex flex-col gap-1.5 text-xs font-medium text-muted-foreground";
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className={`${field} w-40`}>Period
        <NativeSelect name={value === "custom" ? undefined : "days"} value={value} onChange={(e) => setValue(e.target.value)}>
          <option value="">Any time</option>
          {presets.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          <option value="custom">Custom range…</option>
        </NativeSelect>
      </label>
      {value === "custom" ? (
        <>
          <label className={field}>From<Input type="datetime-local" name="from" defaultValue={from ?? ""} required className="w-auto" /></label>
          <label className={field}>To<Input type="datetime-local" name="to" defaultValue={to ?? ""} required className="w-auto" /></label>
        </>
      ) : null}
    </div>
  );
}
