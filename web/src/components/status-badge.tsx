import { label } from "@/lib/format";

const TONE: Record<string, string> = {
  failed: "bad", quality_failed: "bad", budget_blocked: "warn", auth_failed: "bad", error: "bad",
  ready_for_review: "attention", waiting: "attention", warning: "warn", running: "busy", producing: "busy",
  publishing: "busy", paused: "warn", succeeded: "ok", published: "ok", approved: "ok", active: "ok", public: "ok",
};

export function StatusBadge({ value }: { value: string | null | undefined }) {
  return <span className={`badge badge-${(value && TONE[value]) || "neutral"}`}>{label(value)}</span>;
}
