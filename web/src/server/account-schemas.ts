import { z } from "zod";

import { isCountryCode } from "@/lib/countries";
import { normalizeUsername, PERMISSIONS, USERNAME_PATTERN } from "@/lib/permissions";
import { MIN_PASSWORD_LENGTH } from "@/server/password";

// Request bodies of the account routes (FR-1719; contracts/web-app.md). n8n ui-users and the database check again.

export const SignUpBody = z.object({
  username: z.string().transform(normalizeUsername)
    .pipe(z.string().regex(USERNAME_PATTERN, "3 to 32 characters: lowercase letters, digits, dot, dash or underscore, starting with a letter or digit")),
  display_name: z.string().trim().min(1, "Enter your name").max(64),
  password: z.string().min(MIN_PASSWORD_LENGTH, `at least ${MIN_PASSWORD_LENGTH} characters`).max(1024),
}).strict();

export const UserUpdateBody = z.object({
  user_id: z.number().int().positive(),
  permissions: z.array(z.enum(PERMISSIONS)).max(PERMISSIONS.length)
    .refine((p) => new Set(p).size === p.length, "each permission once").optional(),
  status: z.enum(["active", "disabled"]).optional(),
}).strict().refine((b) => b.permissions !== undefined || b.status !== undefined, "Nothing to change.");

// One's own profile (FR-1721; POST /api/profile -> n8n ui-users kind profile). Every field is sent; an empty one
// is cleared (null). The username is not a field: it cannot be changed. web_profiles' CHECKs and
// web_profile_update() check the same rules again.
const CONTROL = /[\u0000-\u001f\u007f]/;
const optional = (inner: z.ZodType<string, string>) =>
  z.string().trim().transform((v) => (v === "" ? null : v)).pipe(inner.nullable()).nullish().transform((v) => v ?? null);
const freeText = (max: number) => z.string().max(max, `at most ${max} characters`).refine((v) => !CONTROL.test(v), "no control characters");
const personName = freeText(64).regex(/^[\p{L}\p{M}][\p{L}\p{M}' .-]*$/u, "letters, spaces, apostrophes, dots or dashes");

/** YYYY-MM-DD, from 1900-01-01 to `today` (the server's date). */
export function birthDateOk(value: string, today: Date = new Date()): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const d = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== value) return false;
  return value >= "1900-01-01" && value <= today.toISOString().slice(0, 10);
}

export const ProfileBody = z.object({
  display_name: optional(freeText(64)),
  first_name: optional(personName),
  last_name: optional(personName),
  date_of_birth: optional(z.string().refine((v) => birthDateOk(v), "a date (YYYY-MM-DD) from 1900-01-01 to today")),
  phone: optional(z.string().regex(/^\+?[0-9][0-9 ()-]{4,22}[0-9]$/, "digits, spaces, dashes or brackets, optionally starting with +")),
  address_line1: optional(freeText(100)),
  address_line2: optional(freeText(100)),
  city: optional(freeText(64)),
  region: optional(freeText(64)),
  postal_code: optional(z.string().regex(/^[A-Za-z0-9][A-Za-z0-9 -]{0,10}[A-Za-z0-9]$/, "2 to 12 letters, digits, spaces or dashes")),
  country: optional(z.string().transform((v) => v.toUpperCase()).pipe(z.string().refine(isCountryCode, "a two-letter country code"))),
}).strict();
export type ProfileInput = z.infer<typeof ProfileBody>;
