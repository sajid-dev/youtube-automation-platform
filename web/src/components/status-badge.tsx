import { Badge } from "@/components/ui/badge";
import { label } from "@/lib/format";

type Tone = "neutral" | "ok" | "warn" | "bad" | "busy" | "attention";

const TONE: Record<string, Tone> = {
  failed: "bad", quality_failed: "bad", budget_blocked: "warn", auth_failed: "bad", error: "bad",
  ready_for_review: "attention", waiting: "attention", warning: "warn", running: "busy", producing: "busy",
  publishing: "busy", paused: "warn", succeeded: "ok", published: "ok", approved: "ok", active: "ok", public: "ok",
};

export function StatusBadge({ value }: { value: string | null | undefined }) {
  return <Badge tone={(value && TONE[value]) || "neutral"}>{label(value)}</Badge>;
}
