import { describe, expect, it } from "vitest";

import { hashPassword, MIN_PASSWORD_LENGTH, parseHash, verifyPassword } from "@/server/password";

const FAST = { log2N: 14, r: 8, p: 1 } as const;

describe("password hashing", () => {
  it("verifies the right password and rejects a wrong one", async () => {
    const hash = await hashPassword("correct horse battery", FAST);
    expect(hash).toMatch(/^scrypt:14:8:1:[A-Za-z0-9_-]+:[A-Za-z0-9_-]+$/);
    expect(hash).not.toContain("$");
    expect(await verifyPassword("correct horse battery", hash)).toBe(true);
    expect(await verifyPassword("correct horse batterz", hash)).toBe(false);
    expect(await verifyPassword("", hash)).toBe(false);
  });

  it("salts every hash", async () => {
    const [a, b] = await Promise.all([hashPassword("same password!", FAST), hashPassword("same password!", FAST)]);
    expect(a).not.toBe(b);
  });

  it("uses N=2^17 by default", async () => {
    expect(await hashPassword("default params ok")).toMatch(/^scrypt:17:8:1:/);
  });

  it("refuses short passwords", async () => {
    await expect(hashPassword("x".repeat(MIN_PASSWORD_LENGTH - 1), FAST)).rejects.toThrow(/at least/);
  });

  it("rejects malformed or out-of-bounds stored hashes without throwing", async () => {
    for (const bad of ["", "CHANGE_ME", "plain-password", "scrypt:30:8:1:AAAAAAAAAAAAAAAAAAAAAA:" + "A".repeat(43),
                       "$argon2id$v=19$m=65536,t=3,p=4$abc$def"]) {
      expect(parseHash(bad)).toBeNull();
      expect(await verifyPassword("anything at all", bad)).toBe(false);
    }
  });
});
