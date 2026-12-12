// Who may do what in the web application (spec FR-1719, plan D13). Pure module: the server routes, the pages
// and the client components share it. The Operator (the sign-in from .env) is the admin and may do everything,
// including managing accounts. Every other account starts as a viewer (no permissions): it reads every page and
// can change nothing, start nothing and spend nothing. The Operator grants permissions task by task on the Users
// page. The list must match the CHECK on web_users.permissions (db/migrations/20261207000027_web_users.sql).

export const PERMISSIONS = [
  "discover_niches",
  "decide_niches",
  "channel_names",
  "manage_channels",
  "produce_videos",
  "review_videos",
  "edit_settings",
  "run_operations",
] as const;
export type Permission = (typeof PERMISSIONS)[number];

export const PERMISSION_INFO: Record<Permission, { label: string; detail: string; ai: boolean }> = {
  discover_niches: { label: "Discover niches", detail: "Run niche discovery and research a typed niche.", ai: true },
  decide_niches: { label: "Decide niches", detail: "Approve or reject niches and niche-to-channel links; make a niche image.", ai: true },
  channel_names: { label: "Channel names", detail: "Set or force a niche's channel name and ask the AI for more names.", ai: true },
  manage_channels: { label: "Manage channels", detail: "Create a channel's n8n workflow; verify, pause and resume channels.", ai: false },
  produce_videos: { label: "Produce videos", detail: "Create stories, produce now, retry and abandon videos.", ai: true },
  review_videos: { label: "Review videos", detail: "Approve, send back or reject stories; approve, schedule or reject a video for YouTube; report a violation and approve its lessons.", ai: true },
  edit_settings: { label: "Edit settings", detail: "Change settings, budgets, providers, prices and quotas.", ai: false },
  run_operations: { label: "Run operations", detail: "Pause or resume production, run the daily plan or housekeeping, take a backup, bulk retry or abandon.", ai: true },
};

export function isPermission(value: unknown): value is Permission {
  return typeof value === "string" && (PERMISSIONS as readonly string[]).includes(value);
}

/** The signed-in account as pages and routes see it. `admin` is the Operator from .env. */
export type Viewer = {
  sub: string;
  id: number | null;
  username: string;
  displayName: string;
  admin: boolean;
  permissions: readonly Permission[];
};

export function can(viewer: Pick<Viewer, "admin" | "permissions"> | null | undefined, permission: Permission): boolean {
  if (!viewer) return false;
  return viewer.admin || viewer.permissions.includes(permission);
}

export function roleLabel(viewer: Pick<Viewer, "admin" | "permissions">): string {
  if (viewer.admin) return "Admin";
  const n = viewer.permissions.length;
  if (n === 0) return "Viewer (read only)";
  if (n === PERMISSIONS.length) return "Operator";
  return `Contributor (${n} of ${PERMISSIONS.length} tasks)`;
}

// ---- the permission each write request needs -------------------------------------------------------------

const ACTION_PERMISSION: Record<string, Permission> = {
  run_niche_discovery: "discover_niches",
  research_niche: "discover_niches",
  generate_niche_image: "decide_niches",
  set_channel_name: "channel_names",
  suggest_channel_names: "channel_names",
  force_channel_name: "channel_names",
  create_channel_workflow: "manage_channels",
  verify_channel: "manage_channels",
  pause_channel: "manage_channels",
  resume_channel: "manage_channels",
  produce_now: "produce_videos",
  retry_video: "produce_videos",
  abandon_video: "produce_videos",
};

const STORY_PERMISSION: Record<string, Permission> = {
  create_stories: "produce_videos",
  approve_story: "review_videos",
  request_story_changes: "review_videos",
  reject_story: "review_videos",
};

export type WriteRoute = "action" | "decision" | "settings" | "operations" | "stories" | "violations";

/** The permission a request body needs on a write route; null when the body names nothing known (refused). */
export function permissionFor(route: WriteRoute, body: unknown): Permission | null {
  const b = (body ?? {}) as Record<string, unknown>;
  switch (route) {
    case "action":
      return ACTION_PERMISSION[String(b.action)] ?? null;
    case "decision":
      return b.subject_type === "video" ? "review_videos" : b.subject_type === "niche" || b.subject_type === "channel_link" ? "decide_niches" : null;
    case "settings":
      return "edit_settings";
    case "operations":
      return "run_operations";
    case "stories":
      return STORY_PERMISSION[String(b.action)] ?? null;
    case "violations":
      return "review_videos";
  }
}

/** Every permission a route can need: an account with none of them is refused before the body is read. */
export function routePermissions(route: WriteRoute): Permission[] {
  switch (route) {
    case "action":
      return [...new Set(Object.values(ACTION_PERMISSION))];
    case "decision":
      return ["review_videos", "decide_niches"];
    case "settings":
      return ["edit_settings"];
    case "operations":
      return ["run_operations"];
    case "stories":
      return [...new Set(Object.values(STORY_PERMISSION))];
    case "violations":
      return ["review_videos"];
  }
}

// ---- sign-up input ---------------------------------------------------------------------------------------

export const USERNAME_PATTERN = /^[a-z0-9][a-z0-9._-]{2,31}$/;
export function normalizeUsername(value: string): string {
  return value.trim().toLowerCase();
}
