import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { verifyPassword } from "../server/password.ts";

// The same vector is checked by the Ansible filter that computes the digest on the Mac
// (tests/test_observatory_filters.py).
const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

describe("verifyPassword", () => {
  it("accepts the password of the shared vector", async () => {
    expect(await verifyPassword(vector.password, vector.digest)).toBe(true);
  });

  it("refuses another password", async () => {
    expect(await verifyPassword(`${vector.password}!`, vector.digest)).toBe(false);
    expect(await verifyPassword("", vector.digest)).toBe(false);
  });

  it("refuses everything when the digest is unreadable", async () => {
    for (const digest of ["", "garbage", "scrypt$32768$8$1$abc", "argon2$1$2$3$abc$def", "scrypt$x$8$1$abc$def"]) {
      expect(await verifyPassword(vector.password, digest)).toBe(false);
    }
  });
});
