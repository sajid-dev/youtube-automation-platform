import "server-only";

import { queryOne } from "@/server/db";
import { OPERATOR_SUB } from "@/server/session";

// Profiles (FR-1721): each account's own personal details, in web_profiles keyed by the session subject
// ('operator' or 'user:<id>'). Read here through the read-only role; changed only through n8n ui-users
// (POST /api/profile, kind profile).

export const PROFILE_FIELDS = ["first_name", "last_name", "date_of_birth", "phone", "address_line1", "address_line2",
  "city", "region", "postal_code", "country"] as const;
export type ProfileField = (typeof PROFILE_FIELDS)[number];

export type Profile = Record<ProfileField, string | null> & {
  /** The Operator's own display name (an account's is web_users.display_name). */
  display_name: string | null;
  updated_at: string | null;
};

export const EMPTY_PROFILE: Profile = {
  display_name: null, first_name: null, last_name: null, date_of_birth: null, phone: null, address_line1: null,
  address_line2: null, city: null, region: null, postal_code: null, country: null, updated_at: null,
};

type Raw = Omit<Profile, "updated_at"> & { updated_at: Date };

export async function getProfile(account: string): Promise<Profile> {
  const r = await queryOne<Raw>(
    `SELECT display_name, first_name, last_name, to_char(date_of_birth, 'YYYY-MM-DD') AS date_of_birth, phone,
            address_line1, address_line2, city, region, postal_code, country, updated_at
       FROM web_profiles WHERE account = $1`, [account]);
  return r ? { ...r, updated_at: r.updated_at.toISOString() } : EMPTY_PROFILE;
}

/**
 * The name shown for the Operator (in the sidebar and on every change it makes): its profile's display name,
 * else its first and last name, else the reviewer name from Settings (operator_name); null when none is set.
 */
export async function operatorDisplayName(): Promise<string | null> {
  const r = await queryOne<{ name: string | null }>(
    `SELECT coalesce(p.display_name, nullif(btrim(concat_ws(' ', p.first_name, p.last_name)), ''),
                     nullif(btrim(setting('operator_name') #>> '{}'), '')) AS name
       FROM (SELECT 1) one LEFT JOIN web_profiles p ON p.account = $1`, [OPERATOR_SUB]);
  return r?.name ?? null;
}
