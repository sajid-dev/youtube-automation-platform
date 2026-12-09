import { Badge } from "@/components/ui/badge";
import { label } from "@/lib/format";

export type Tone = "neutral" | "ok" | "warn" | "bad" | "busy" | "attention";

const TONE: Record<string, Tone> = {
  failed: "bad", quality_failed: "bad", budget_blocked: "warn", auth_failed: "bad", error: "bad",
  story_review: "attention", ready_for_review: "attention", waiting: "attention", warning: "warn", running: "busy", producing: "busy",
  publishing: "busy", paused: "warn", succeeded: "ok", published: "ok", approved: "ok", active: "ok", public: "ok",
};

/** The colour group of a status (also used by the Overview's status bar). */
export function statusTone(value: string | null | undefined): Tone {
  return (value && TONE[value]) || "neutral";
}

export function StatusBadge({ value }: { value: string | null | undefined }) {
  return <Badge tone={statusTone(value)}>{label(value)}</Badge>;
}
