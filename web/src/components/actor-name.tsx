import { actorLabel, type Actor } from "@/lib/actor";

// Who did it (FR-1720): the signed-in web account behind a change, "Display Name (username)"; a dash for
// what n8n did on its own (schedules, pipeline stages) or changes recorded before accounts were tracked.
export function ActorName({ actor }: { actor: Pick<Actor, "username" | "display_name" | "kind"> | null }) {
  if (!actor) return <span className="text-muted-foreground" title="Not a change from the web application">—</span>;
  return (
    <span className="whitespace-nowrap" data-actor={actor.username} title={actor.kind === "operator" ? "The Operator" : "Web account"}>
      {actorLabel(actor)}
    </span>
  );
}
