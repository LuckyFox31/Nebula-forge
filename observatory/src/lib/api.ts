import { changesSomething, CSRF_HEADER } from "../../shared/csrf";
import { i18n } from "@/i18n";

// Calls to the API of the Observatory. A request that changes something carries the CSRF token
// of the session (stores/session.ts); the session itself is an HttpOnly cookie.

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** The field of the form the refusal is about, when the API tells it; null otherwise. */
    readonly field: string | null = null,
    /** Whether the refusal is of a Skill modified in place since installed: an update asks before overwriting it. */
    readonly modified = false,
    /** Whether the refusal is of a file changed since it was read: the editor offers to read it again. */
    readonly changed = false,
    /** Whether the refusal is of an unreadable Chart: never opened, nor written. */
    readonly unreadable = false,
    /** Whether the refusal is of a Chart heavier than the ceiling of the Charts: nothing written. */
    readonly tooLarge = false,
    /** Whether the refusal is of a disconnection that erased nothing: the owner may forget the account. */
    readonly notUninstalled = false,
  ) {
    super(message);
  }
}

let csrfToken = "";

export function setCsrfToken(token: string) {
  csrfToken = token;
}

export async function api<T = unknown>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = init.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (changesSomething(method) && csrfToken) headers[CSRF_HEADER] = csrfToken;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, i18n.global.t("errors.noAnswer"));
  }
  if (response.status === 204) return undefined as T;
  const data = (await response.json().catch(() => ({}))) as { error?: string; field?: string | null; modified?: boolean; changed?: boolean; unreadable?: boolean; tooLarge?: boolean; notUninstalled?: boolean };
  if (!response.ok) {
    throw new ApiError(
      response.status,
      data.error ?? i18n.global.t("errors.unexpected", { status: response.status }),
      data.field ?? null,
      data.modified === true,
      data.changed === true,
      data.unreadable === true,
      data.tooLarge === true,
      data.notUninstalled === true,
    );
  }
  return data as T;
}

/** The message to show for an error caught around a call to the API. */
export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : i18n.global.t("errors.generic");
}
