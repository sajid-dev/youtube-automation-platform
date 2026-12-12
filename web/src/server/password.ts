// Operator password hashing with scrypt from Node's standard library (constitution III: argon2id or
// an equivalent memory-hard function; no native add-on needed). Stored format, free of `$` so Docker
// Compose does not interpolate it in .env:
//   scrypt:<log2 N>:<r>:<p>:<salt base64url>:<hash base64url>
// Pure module (no secrets, no `server-only`) so scripts/hash-password.ts can reuse it.
import { randomBytes, scrypt as scryptCb, timingSafeEqual, type ScryptOptions } from "node:crypto";

const KEY_LENGTH = 32;
const SALT_LENGTH = 16;
export type ScryptParams = { log2N: number; r: number; p: number };
export const DEFAULT_PARAMS: Readonly<ScryptParams> = { log2N: 17, r: 8, p: 1 };
export const MIN_PASSWORD_LENGTH = 12;

function scrypt(password: string, salt: Buffer, keylen: number, opts: ScryptOptions): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    scryptCb(password, salt, keylen, opts, (err, key) => (err ? reject(err) : resolve(key)));
  });
}

function options(log2N: number, r: number, p: number): ScryptOptions {
  const N = 2 ** log2N;
  return { N, r, p, maxmem: 128 * N * r * p + 32 * 1024 * 1024 };
}

export async function hashPassword(password: string, params: Readonly<ScryptParams> = DEFAULT_PARAMS): Promise<string> {
  if (password.length < MIN_PASSWORD_LENGTH) {
    throw new Error(`password must have at least ${MIN_PASSWORD_LENGTH} characters`);
  }
  const salt = randomBytes(SALT_LENGTH);
  const key = await scrypt(password, salt, KEY_LENGTH, options(params.log2N, params.r, params.p));
  return ["scrypt", params.log2N, params.r, params.p, salt.toString("base64url"), key.toString("base64url")].join(":");
}

type Parsed = { log2N: number; r: number; p: number; salt: Buffer; key: Buffer };

// Bounds keep a malformed .env value from making a sign-in attempt use excessive memory or time.
export function parseHash(stored: string): Parsed | null {
  const m = /^scrypt:(\d{1,2}):(\d{1,2}):(\d):([A-Za-z0-9_-]{16,}):([A-Za-z0-9_-]{32,})$/.exec(stored.trim());
  if (!m) return null;
  const [log2N, r, p] = [Number(m[1]), Number(m[2]), Number(m[3])];
  if (log2N < 14 || log2N > 20 || r < 1 || r > 16 || p < 1 || p > 4) return null;
  const salt = Buffer.from(m[4] ?? "", "base64url");
  const key = Buffer.from(m[5] ?? "", "base64url");
  if (salt.length < SALT_LENGTH || key.length !== KEY_LENGTH) return null;
  return { log2N, r, p, salt, key };
}

export async function verifyPassword(password: string, stored: string): Promise<boolean> {
  const parsed = parseHash(stored);
  if (!parsed || password.length === 0 || password.length > 1024) return false;
  const key = await scrypt(password, parsed.salt, KEY_LENGTH, options(parsed.log2N, parsed.r, parsed.p));
  return timingSafeEqual(key, parsed.key);
}
