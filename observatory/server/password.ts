import { scrypt, timingSafeEqual } from "node:crypto";

// Same format as the Ansible filter that computes the digest on the Mac
// (roles/observatory/filter_plugins/observatory.py): scrypt$<N>$<r>$<p>$<salt>$<key>, base64url.
const DIGEST = /^scrypt\$(\d+)\$(\d+)\$(\d+)\$([A-Za-z0-9_-]+)\$([A-Za-z0-9_-]+)$/;
// scrypt needs 128 * N * r bytes: 32 MiB with the parameters of the role, the default limit of Node.
const MAXMEM = 64 * 1024 * 1024;

function derive(password: string, salt: Buffer, length: number, N: number, r: number, p: number): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    scrypt(password, salt, length, { N, r, p, maxmem: MAXMEM }, (error, key) => (error ? reject(error) : resolve(key)));
  });
}

/** Tells whether the password matches the digest. An unreadable digest matches nothing. */
export async function verifyPassword(password: string, digest: string): Promise<boolean> {
  const match = DIGEST.exec(digest);
  if (!match) return false;
  const [, N, r, p, salt, key] = match as unknown as [string, string, string, string, string, string];
  const expected = Buffer.from(key, "base64url");
  try {
    const actual = await derive(password, Buffer.from(salt, "base64url"), expected.length, Number(N), Number(r), Number(p));
    return timingSafeEqual(actual, expected);
  } catch {
    return false;
  }
}
