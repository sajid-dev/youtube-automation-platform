// Who did it (FR-1720). Pure module shared by the server and the pages.
//
// The actor is the signed-in account behind a change made in the web application: the Operator (the sign-in
// from .env) or a web_users account. The server builds it from its session and sends it to n8n (X-Ytauto-Actor);
// the database stamps it on events (data.actor) and approvals (decided_by, decided_by_name).

export type Actor = {
  kind: "operator" | "user";
  username: string;
  display_name: string;
  user_id: number | null;
};

/** The actor stored in an event's data, or null when the event did not come from a signed-in web account. */
export function parseActor(value: unknown): Actor | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const v = value as Record<string, unknown>;
  if ((v.kind !== "operator" && v.kind !== "user") || typeof v.username !== "string" || !v.username) return null;
  const display = typeof v.display_name === "string" && v.display_name.trim() ? v.display_name : v.username;
  const id = typeof v.user_id === "number" && Number.isSafeInteger(v.user_id) ? v.user_id : null;
  return { kind: v.kind, username: v.username, display_name: display, user_id: id };
}

/** Who decided an approval: the web account that made it (decided_by), else the reviewer name recorded with it. */
export function deciderLabel(a: { decided_by?: string | null; decided_by_name?: string | null; reviewer?: string | null }): string {
  if (a.decided_by) return actorLabel({ username: a.decided_by, display_name: a.decided_by_name ?? a.decided_by });
  return a.reviewer || "—";
}

/** "Ana Núñez (ana)", or only the username when the display name is the same. */
export function actorLabel(actor: Pick<Actor, "username" | "display_name">): string {
  return actor.display_name && actor.display_name !== actor.username ? `${actor.display_name} (${actor.username})` : actor.username;
}
