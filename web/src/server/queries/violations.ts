import "server-only";

import { query } from "@/server/db";

export type ViolationLesson = { id: number; text: string; status: "proposed" | "approved" | "rejected"; all_channels: boolean };
export type ViolationReport = {
  id: number; violation_type: string; notice: string; comment: string | null; status: "analyzing" | "ready" | "failed";
  stale: boolean; reported_by: string; created_at: string;
  error: { code: string; message: string } | null;
  report: {
    issue: string;
    reasons: { reason: string; where: string; likelihood: string }[];
    policies: { name: string; why: string; links: { url: string; title: string }[] }[];
    corrections: string[];
    similar: { report_id: number; video_id: number; issue: string }[];
  } | null;
  lessons: ViolationLesson[];
};

// Newest first (spec 029). "stale": still analyzing after 15 minutes, so it may be started again.
export function violationReports(videoId: number) {
  return query<ViolationReport>(
    `SELECT r.id, r.violation_type, r.notice, r.comment, r.status, r.report, r.error, r.reported_by, r.created_at,
            r.status = 'analyzing' AND r.started_at < now() - interval '15 minutes' AS stale,
            coalesce((SELECT json_agg(json_build_object('id', l.id, 'text', l.text, 'status', l.status, 'all_channels', l.channel_id IS NULL) ORDER BY l.id)
                        FROM violation_lessons l WHERE l.report_id = r.id), '[]') AS lessons
       FROM violation_reports r WHERE r.video_id = $1 ORDER BY r.id DESC`, [videoId]);
}
