import "server-only";

import { isPermission, type Permission } from "@/lib/permissions";
import { query, queryOne } from "@/server/db";

// Web application accounts (web_users; FR-1719). Read through the read-only role: sign-in checks and the
// Users page. Every change goes through n8n ui-users (POST /api/signup, POST /api/users).

export type WebUserRow = {
  id: number;
  username: string;
  display_name: string;
  permissions: Permission[];
  status: "active" | "disabled";
  created_at: string;
  updated_at: string;
};

type Raw = Omit<WebUserRow, "permissions" | "created_at" | "updated_at"> & { permissions: string[]; created_at: Date; updated_at: Date };

const COLUMNS = "id, username, display_name, permissions, status, created_at, updated_at";

function row(r: Raw): WebUserRow {
  return { ...r, permissions: r.permissions.filter(isPermission), created_at: r.created_at.toISOString(), updated_at: r.updated_at.toISOString() };
}

export async function getWebUser(id: number): Promise<WebUserRow | null> {
  const r = await queryOne<Raw>(`SELECT ${COLUMNS} FROM web_users WHERE id = $1`, [id]);
  return r ? row(r) : null;
}

/** For the sign-in check only: the one place the password hash is read. Never return it to a page. */
export async function findWebUserForLogin(username: string): Promise<(WebUserRow & { password_hash: string }) | null> {
  const r = await queryOne<Raw & { password_hash: string }>(
    `SELECT ${COLUMNS}, password_hash FROM web_users WHERE username = $1`, [username.trim().toLowerCase()]);
  return r ? { ...row(r), password_hash: r.password_hash } : null;
}

export async function listWebUsers(): Promise<WebUserRow[]> {
  return (await query<Raw>(`SELECT ${COLUMNS} FROM web_users ORDER BY status, lower(display_name), id`)).map(row);
}
