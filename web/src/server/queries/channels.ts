import "server-only";

import type { BudgetPeriod } from "@/lib/format";
import { query, queryOne } from "@/server/db";

// Channel management read model (T121, contracts/web-app.md /channels). Reads existing records only;
// today's and the budget period's spend come from budget_status(), the function n8n uses to enforce the caps. Changes go
// through POST /api/actions -> n8n ui-review-decision.

export const CHANNEL_STATUSES = ["onboarding", "active", "paused", "auth_failed"] as const;

export type ChannelListRow = {
  id: number; slug: string; display_name: string; status: string; niche_id: number | null; niche_name: string | null;
  allocation_weight: number; budget_usd: number | null; budget_period: BudgetPeriod; last_auth_check_at: Date | null;
  last_auth_ok: boolean | null; videos_today: number; spent_today_usd: number; spent_period_usd: number;
};

export type ChannelDetail = ChannelListRow & {
  youtube_channel_id: string | null; niche_status: string | null; adapter_workflow_id: string | null;
  language: string; made_for_kids: boolean; allowed_formats: string[]; drive_root_folder_id: string | null;
  link_decision: string | null; link_decided_at: Date | null; remaining_period_usd: number | null;
};

export type ChannelVideo = {
  id: number; production_date: string; slot_number: number; format: string; status: string; title: string | null;
};

export type ChannelEvent = {
  id: number; occurred_at: Date; level: string; type: string; video_id: number | null; message: string | null;
};

// Shared columns: $1 is the production day (budget_today()).
const CHANNEL_COLUMNS = `
  c.id, c.slug, c.display_name, c.status::text AS status, c.niche_id, n.name AS niche_name,
  c.allocation_weight, c.budget_usd, c.budget_period::text AS budget_period, c.last_auth_check_at, c.last_auth_ok,
  (SELECT count(*) FROM videos v WHERE v.channel_id = c.id AND v.production_date = $1::date) AS videos_today,
  (b.s ->> 'channel_charged_today_usd')::numeric AS spent_today_usd,
  (b.s ->> 'channel_charged_usd')::numeric AS spent_period_usd`;

const CHANNEL_FROM = `
  FROM channels c
  LEFT JOIN niches n ON n.id = c.niche_id
  CROSS JOIN LATERAL (SELECT budget_status(c.id, NULL) AS s) b`;

export async function listChannels(day: string): Promise<ChannelListRow[]> {
  return query<ChannelListRow>(
    `SELECT ${CHANNEL_COLUMNS} ${CHANNEL_FROM}
      WHERE c.status <> 'system'
      ORDER BY c.display_name, c.id`, [day]);
}

export async function channelDetail(id: number, day: string) {
  const channel = await queryOne<ChannelDetail>(
    `SELECT ${CHANNEL_COLUMNS},
            c.youtube_channel_id, n.status::text AS niche_status, c.adapter_workflow_id, c.language, c.made_for_kids,
            c.allowed_formats::text[] AS allowed_formats, c.drive_root_folder_id,
            (b.s ->> 'channel_remaining_usd')::numeric AS remaining_period_usd,
            l.decision::text AS link_decision, l.decided_at AS link_decided_at
       ${CHANNEL_FROM}
       LEFT JOIN LATERAL (
         SELECT a.decision, a.decided_at FROM approvals a
          WHERE a.subject_type = 'channel_link' AND a.channel_id = c.id AND a.niche_id = c.niche_id AND NOT a.is_void
          ORDER BY a.decided_at DESC, a.id DESC LIMIT 1) l ON true
      WHERE c.id = $2::bigint AND c.status <> 'system'`, [day, id]);
  if (!channel) return null;
  const [videos, events] = await Promise.all([
    query<ChannelVideo>(
      `SELECT v.id, to_char(v.production_date, 'YYYY-MM-DD') AS production_date, v.slot_number,
              v.format::text AS format, v.status::text AS status, t.title
         FROM videos v LEFT JOIN topics t ON t.id = v.topic_id
        WHERE v.channel_id = $1::bigint
        ORDER BY v.production_date DESC, v.slot_number DESC, v.id DESC LIMIT 20`, [id]),
    query<ChannelEvent>(
      `SELECT e.id, e.occurred_at, e.level::text AS level, e.type, e.video_id, e.message
         FROM events e
        WHERE e.channel_id = $1::bigint
        ORDER BY e.occurred_at DESC, e.id DESC LIMIT 20`, [id]),
  ]);
  return { channel, videos, events };
}

// Drive folder IDs are opaque; only a plausible ID becomes a link.
export function driveFolderLink(folderId: string | null): string | null {
  return folderId && /^[A-Za-z0-9_-]{10,200}$/.test(folderId)
    ? `https://drive.google.com/drive/folders/${folderId}` : null;
}

// Which actions the channel page offers for a status (the webhook enforces the same rules).
export function channelActions(status: string): { pause: boolean; resume: boolean; produce: boolean } {
  return {
    pause: status === "active" || status === "auth_failed",
    resume: status === "paused",
    produce: status === "active",
  };
}

/** A page of the n8n editor, e.g. `workflow/<id>` or `home/credentials/<id>`. */
export function n8nUrl(editorUrl: string, path: string): string {
  return `${editorUrl.replace(/\/+$/, "")}/${path.replace(/^\/+/, "")}`;
}

/** The n8n onboarding form. Given a niche, the link fills the form with it (hidden field `niche`) and with its
 * channel name and slug, and its channel workflow when it has one: n8n fills form fields from query
 * parameters named by the field label. */
export function onboardingFormUrl(editorUrl: string,
  niche?: { id: number; channel_name: string; channel_slug: string; adapter_workflow_id?: string | null }): string {
  const base = `${editorUrl.replace(/\/+$/, "")}/form/channel-onboarding`;
  if (!niche) return base;
  const pairs: [string, string][] = [["niche", String(niche.id)], ["Display name", niche.channel_name], ["Channel slug", niche.channel_slug]];
  if (niche.adapter_workflow_id) pairs.push(["Adapter workflow ID", niche.adapter_workflow_id]);
  const q = pairs.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join("&");
  return `${base}?${q}`;
}
