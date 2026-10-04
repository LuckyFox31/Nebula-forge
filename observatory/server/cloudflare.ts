// The API of Cloudflare Access, with the Access token of the server (ADR 0020): valid on the whole
// account, it never leaves this module, nor any message.

export const CLOUDFLARE_API = "https://api.cloudflare.com/client/v4";

/** What Cloudflare answers: the result, and for a list, its pages. */
export interface CloudflareAnswer<T> {
  result: T;
  result_info?: { total_pages?: number };
}

/** The API of Access of one account: paths relative to /accounts/<id>/access/, such as "apps?per_page=1000". */
export interface CloudflareApi {
  request<T>(method: "GET" | "POST" | "PUT" | "DELETE", path: string, body?: unknown): Promise<CloudflareAnswer<T>>;
}

/** A refusal of Cloudflare, or a failure to reach it, in its own words. */
export class CloudflareError extends Error {}

/** The API of Access of the account, through fetch. */
export function createCloudflareApi(accountId: string, token: string, fetchImpl: typeof fetch = fetch): CloudflareApi {
  return {
    async request<T>(method: string, path: string, body?: unknown) {
      const what = `${method} access/${path.split("?")[0]}`;
      let response: Response;
      try {
        response = await fetchImpl(`${CLOUDFLARE_API}/accounts/${accountId}/access/${path}`, {
          method,
          headers: {
            Authorization: `Bearer ${token}`,
            ...(body === undefined ? {} : { "Content-Type": "application/json" }),
          },
          body: body === undefined ? undefined : JSON.stringify(body),
          signal: AbortSignal.timeout(30_000),
        });
      } catch (error) {
        throw new CloudflareError(`${what}: cannot reach Cloudflare: ${error instanceof Error ? error.message : String(error)}`);
      }
      const answer = (await response.json().catch(() => null)) as
        | (CloudflareAnswer<T> & { success?: boolean; errors?: { code?: number; message?: string }[] })
        | null;
      if (!response.ok || answer === null || answer.success === false) {
        const errors = (answer?.errors ?? []).map((error) => `${error.code ?? "?"} ${error.message ?? ""}`.trim());
        throw new CloudflareError(`${what}: HTTP ${response.status}${errors.length ? `, ${errors.join("; ")}` : ""}`);
      }
      return answer;
    },
  };
}
