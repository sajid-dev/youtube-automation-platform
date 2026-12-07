import { z } from "zod";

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
