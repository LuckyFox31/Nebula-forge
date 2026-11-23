import { INSTALLED_PATH, RETURN_PATH } from "../../shared/github.ts";

// What GitHub comes back with (ADR 0035): the code of the App it made and the state of its start, or only the word that
// an App was installed or changed. GitHub reaches a page of the interface, and not the API: the cookie of the session
// is SameSite=Strict, which a browser leaves out of a request another site leads to, but not out of those the page then
// makes. The code and the state leave the address, and so the history, before anything else runs: main.ts imports this
// first. They stay in memory alone, for GithubReturnPage.

export type GithubReturn = { kind: "created"; code: string; state: string } | { kind: "installed" };

/** What an address of GitHub's return holds; null for another address, or one already read. */
export function readReturn(pathname: string, search: string): GithubReturn | null {
  if (pathname === INSTALLED_PATH) return { kind: "installed" };
  if (pathname !== RETURN_PATH) return null;
  const query = new URLSearchParams(search);
  if (!query.has("code") && !query.has("state")) return null;
  return { kind: "created", code: query.get("code") ?? "", state: query.get("state") ?? "" };
}

interface Page {
  location: { pathname: string; search: string };
  history: { state: unknown; replaceState(data: unknown, unused: string, url: string): void };
}

/** Reads the return the page was opened with, and takes it out of its address. */
export function captureReturn({ location, history }: Page): GithubReturn | null {
  const found = readReturn(location.pathname, location.search);
  if (found !== null || location.pathname === RETURN_PATH) history.replaceState(history.state, "", location.pathname);
  return found;
}

// No window in the tests, nor its type in those of the server.
const page = (globalThis as { window?: Page }).window;
let held = page === undefined ? null : captureReturn(page);

/** Where a return of GitHub that waits for the session leads; null without one. */
export function heldReturnPath(): string | null {
  return held === null ? null : held.kind === "created" ? RETURN_PATH : INSTALLED_PATH;
}

/** The return of GitHub, given once. */
export function takeReturn(): GithubReturn | null {
  const given = held;
  held = null;
  return given;
}
