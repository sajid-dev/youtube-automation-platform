// The Setup page (FR-1717): the runbooks in docs/runbooks, in the order an installation needs them.
// The files are shown unchanged; this module only orders them and maps their links into the page.

export const SETUP_DOCS = [
  { id: "installation", title: "Installation", summary: "Docker, .env, the stack and the n8n credentials." },
  { id: "web-app", title: "Web app", summary: "Sign-in, the pages and the general settings." },
  { id: "channel-onboarding", title: "Google & channels", summary: "Google Cloud, Drive, quotas and each YouTube channel." },
  { id: "provider-keys", title: "Provider keys", summary: "Anthropic, YouTube research, images, voice and embeddings." },
  { id: "provider-pricing", title: "Prices & quotas", summary: "A price for every paid model, and the YouTube quotas." },
  { id: "startup-shutdown", title: "Start / stop", summary: "Starting, stopping, status, logs and upgrades." },
  { id: "backup-restore", title: "Backups", summary: "What is backed up, and checking a restore." },
  { id: "failure-recovery", title: "Failure recovery", summary: "Stopped videos, outages and channel authorization." },
  { id: "credential-rotation", title: "Credential rotation", summary: "Rotating keys and what to do after a leak." },
] as const;

export type SetupDocId = (typeof SETUP_DOCS)[number]["id"];

export function setupDoc(id: string | undefined) {
  return SETUP_DOCS.find((d) => d.id === id) ?? SETUP_DOCS[0];
}

/** The page of one runbook, optionally at a heading. */
export function setupHref(id: SetupDocId, hash?: string): string {
  return `/setup?doc=${id}${hash ? `#${hash}` : ""}`;
}

/** GitHub-style heading anchor: "4. Settings the stack needs" -> "4-settings-the-stack-needs". */
export function headingId(text: string): string {
  return text.toLowerCase().trim().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");
}

export type DocLink = { kind: "internal"; href: string } | { kind: "external"; href: string } | { kind: "text" };

/**
 * Where a link in a runbook goes on the Setup page: another runbook becomes its tab, a heading in the
 * same runbook stays an anchor, http(s) and mailto links open outside, and anything else (a file in
 * the repository, a relative path) has no page here and is shown as text.
 */
export function docLink(href: string | undefined): DocLink {
  if (!href) return { kind: "text" };
  if (href.startsWith("#")) return { kind: "internal", href };
  // The runbooks address this application as http://localhost:3000; such links stay in the app.
  const own = /^http:\/\/localhost:3000(\/[^\s]*)?$/i.exec(href);
  if (own) return { kind: "internal", href: own[1] ?? "/" };
  if (/^(https?:|mailto:)/i.test(href)) return { kind: "external", href };
  const m = /^(?:\.\/)?([a-z0-9-]+)\.md(?:#(.+))?$/.exec(href);
  const doc = m ? SETUP_DOCS.find((d) => d.id === m[1]) : undefined;
  if (doc) return { kind: "internal", href: setupHref(doc.id, m?.[2]) };
  return { kind: "text" };
}

export type CheckState = "ok" | "todo" | "warn";
/** One thing the stack can see about a setup step; href is the page where the step is done. */
export type SetupCheck = { id: string; label: string; state: CheckState; detail: string; href?: string };

/** The state of a list of checks: todo wins over warn, and an empty list is ok. */
export function overall(checks: readonly SetupCheck[]): CheckState {
  if (checks.some((c) => c.state === "todo")) return "todo";
  if (checks.some((c) => c.state === "warn")) return "warn";
  return "ok";
}
