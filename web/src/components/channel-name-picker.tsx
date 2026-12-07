"use client";

import { useId, useState } from "react";

import { Input } from "@/components/ui/input";
import { channelSlug } from "@/lib/channel-name";
import { cn } from "@/lib/utils";

const OTHER = "\u0000other";

/** The name a picker starts with: the chosen one, else the first suggestion, else "". */
export function firstChannelName(suggestions: string[], initial?: string | null): string {
  return initial ?? suggestions[0] ?? "";
}

/**
 * Pick one of the channel names discovery suggested for a niche, or type another (FR-209). Shows the
 * slug the channel will get. Controlled by its parent through `onChange(name)`; "" means nothing chosen.
 */
export function ChannelNamePicker({ suggestions, initial, onChange, className }: {
  suggestions: string[]; initial?: string | null; onChange: (name: string) => void; className?: string;
}) {
  const group = useId();
  const start = firstChannelName(suggestions, initial);
  const listed = suggestions.includes(start);
  const [choice, setChoice] = useState(listed ? start : OTHER);
  const [typed, setTyped] = useState(listed ? "" : start);
  const name = choice === OTHER ? typed : choice;
  const slug = channelSlug(name.trim());

  function pick(value: string, text = typed) {
    setChoice(value);
    onChange(value === OTHER ? text : value);
  }

  const option = "flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-accent/60";
  return (
    <fieldset className={cn("flex min-w-0 flex-col gap-1", className)} data-testid="channel-name-picker">
      <legend className="mb-1 text-xs font-medium text-muted-foreground">Channel name</legend>
      {suggestions.map((s) => (
        <label key={s} className={option}>
          <input type="radio" name={group} value={s} checked={choice === s} onChange={() => pick(s)} className="accent-current" />
          <span className="min-w-0 break-words">{s}</span>
        </label>
      ))}
      <label className={cn(option, "flex-wrap")}>
        <input type="radio" name={group} value={OTHER} checked={choice === OTHER} onChange={() => pick(OTHER)} className="accent-current" />
        <span>{suggestions.length ? "Another name" : "Name"}</span>
        <Input value={typed} maxLength={100} placeholder="e.g. Kitchen Physics" aria-label="Channel name"
          className="h-8 min-w-40 flex-1"
          onFocus={() => { if (choice !== OTHER) pick(OTHER); }}
          onChange={(e) => { setTyped(e.target.value); pick(OTHER, e.target.value); }} />
      </label>
      <span className="px-2 text-xs text-muted-foreground">
        Slug: {slug ? <code>{slug}</code> : "—"}
      </span>
    </fieldset>
  );
}
