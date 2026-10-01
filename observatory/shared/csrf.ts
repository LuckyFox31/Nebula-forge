// Shared by the server and the interface: which requests change something, hence carry the CSRF
// token of the session, and in which header.
export const CSRF_HEADER = "X-CSRF-Token";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export function changesSomething(method: string): boolean {
  return !SAFE_METHODS.has(method.toUpperCase());
}
