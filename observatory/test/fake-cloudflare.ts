import { randomUUID } from "node:crypto";
import { type CloudflareApi, CloudflareError } from "../server/cloudflare.ts";

// A fake API of Cloudflare Access, in memory, for the sync of the Guests: the applications, the
// reusable policies, the login methods and the users of Zero Trust of one account, with the sessions
// each user has open. It answers as Cloudflare does where the sync depends on it: an application
// returns its policies whole, a policy attached to an application cannot be deleted, revoke_user
// ends every session of the user, and deleting a user frees its seat.

type Resource = Record<string, unknown> & { id: string };

export interface FakeUser {
  id: string;
  email: string;
  /** The applications it has a session on, by name. */
  sessions: string[];
}

export interface Call {
  method: string;
  path: string;
  body?: unknown;
}

export const OWNER = "owner@example.com";

export class FakeCloudflare implements CloudflareApi {
  apps: Resource[] = [];
  policies: Resource[] = [];
  identityProviders: Resource[] = [{ id: "otp-id", name: "One-time PIN", type: "onetimepin" }];
  users: FakeUser[] = [];
  calls: Call[] = [];
  /** Makes the next requests that match fail, as Cloudflare would. */
  failing: ((call: Call) => boolean) | null = null;

  /** The account as playbooks/cloudflare.yml leaves it, with objects of someone else besides. */
  constructor() {
    this.policies.push(
      policy("owner-policy", "Nebula owner", [OWNER], { mfa_disabled: false }),
      policy("owner-enrollment", "Nebula owner, MFA enrollment", [OWNER], { mfa_disabled: true }),
      policy("guests-enrollment", "Nebula guests, MFA enrollment", ["nobody@nebula.invalid"], { mfa_disabled: true }),
      policy("foreign-policy", "Team of someone else", ["team@else.example"], { mfa_disabled: true }),
    );
    this.apps.push(
      {
        id: "wildcard-app",
        name: "Nebula Previews",
        type: "self_hosted",
        domain: "*.example.com",
        self_hosted_domains: ["*.example.com"],
        policies: [{ ...this.policy("owner-policy"), precedence: 1 }],
        allowed_idps: ["otp-id"],
      },
      {
        id: "launcher-app",
        name: "App Launcher",
        type: "app_launcher",
        policies: [
          { ...this.policy("owner-enrollment"), precedence: 1 },
          { ...this.policy("guests-enrollment"), precedence: 2 },
        ],
        allowed_idps: ["otp-id"],
      },
      {
        id: "foreign-app",
        name: "Wiki of someone else",
        type: "self_hosted",
        domain: "wiki.else.example",
        self_hosted_domains: ["wiki.else.example"],
        policies: [{ ...this.policy("foreign-policy"), precedence: 1 }],
        allowed_idps: ["otp-id"],
      },
    );
    this.users.push({ id: "owner-user", email: OWNER, sessions: ["Nebula Previews"] });
  }

  policy(id: string): Resource {
    const found = this.policies.find((candidate) => candidate.id === id);
    if (!found) throw new Error(`no policy ${id}`);
    return found;
  }

  /** A user who logged in to these applications, and still has a session on them. */
  login(email: string, ...apps: string[]): FakeUser {
    let user = this.users.find((candidate) => candidate.email === email);
    if (!user) {
      user = { id: `user-${randomUUID()}`, email, sessions: [] };
      this.users.push(user);
    }
    user.sessions.push(...apps);
    return user;
  }

  /** The applications whose names start so. */
  appsNamed(prefix: string): Resource[] {
    return this.apps.filter((app) => String(app.name).startsWith(prefix));
  }

  /** The emails a policy lets in. */
  emails(policyName: string): string[] {
    const found = this.policies.find((candidate) => candidate.name === policyName);
    if (!found) throw new Error(`no policy named ${policyName}`);
    return (found.include as { email: { email: string } }[]).map((rule) => rule.email.email);
  }

  /** The calls that changed something. */
  writes(): Call[] {
    return this.calls.filter((call) => call.method !== "GET");
  }

  /** A deep copy of what the account holds, to compare before and after. */
  snapshot() {
    return structuredClone({ apps: this.apps, policies: this.policies, users: this.users });
  }

  async request<T>(method: "GET" | "POST" | "PUT" | "DELETE", path: string, body?: unknown) {
    const call: Call = body === undefined ? { method, path } : { method, path, body: structuredClone(body) };
    this.calls.push(call);
    if (this.failing?.(call)) throw new CloudflareError(`${method} access/${path}: HTTP 500, 10000 internal error`);
    const [route = "", query = ""] = path.split("?");
    const [collection, id, extra] = route.split("/");
    const answer = (result: unknown) => ({ result: structuredClone(result) as T, result_info: { total_pages: 1 } });

    if (collection === "apps" || collection === "policies") {
      const list = collection === "apps" ? this.apps : this.policies;
      if (method === "GET" && id === undefined) return answer(list);
      if (method === "POST" && id === undefined) {
        const created = this.store(collection, { ...(body as object), id: `${collection}-${randomUUID()}` });
        list.push(created);
        return answer(created);
      }
      const index = list.findIndex((candidate) => candidate.id === id);
      if (index < 0 || extra !== undefined) throw new CloudflareError(`${method} access/${route}: HTTP 404`);
      if (method === "PUT") {
        list[index] = this.store(collection, { ...(body as object), id: id! });
        return answer(list[index]);
      }
      if (method === "DELETE") {
        if (collection === "policies" && this.apps.some((app) => (app.policies as Resource[]).some((p) => p.id === id))) {
          throw new CloudflareError(`DELETE access/${route}: HTTP 400, 12130 policy is in use by an application`);
        }
        list.splice(index, 1);
        return answer({ id });
      }
    }
    if (collection === "identity_providers" && method === "GET") return answer(this.identityProviders);
    if (collection === "users" && method === "GET" && id === undefined) {
      const email = new URLSearchParams(query).get("email");
      return answer(this.users.filter((user) => email === null || user.email === email).map(({ sessions, ...user }) => user));
    }
    if (collection === "users" && method === "DELETE") {
      const index = this.users.findIndex((user) => user.id === id);
      if (index < 0) throw new CloudflareError(`DELETE access/${route}: HTTP 404`);
      this.users.splice(index, 1);
      return answer({ id });
    }
    if (route === "organizations/revoke_user" && method === "POST") {
      const user = this.users.find((candidate) => candidate.email === (body as { email: string }).email);
      if (user) user.sessions = [];
      return answer(true);
    }
    throw new CloudflareError(`${method} access/${path}: HTTP 404, no such route in the fake`);
  }

  /**
   * As Cloudflare stores it: a policy of the account is reusable, whatever the body says; an
   * application holds its policies whole, with their precedence.
   */
  private store(collection: string, resource: Resource): Resource {
    if (collection === "policies") return { ...resource, reusable: true };
    if (!Array.isArray(resource.policies)) return resource;
    const policies = (resource.policies as { id: string; precedence: number }[]).map((link) => ({
      ...this.policy(link.id),
      precedence: link.precedence,
    }));
    return { ...resource, policies };
  }
}

function policy(id: string, name: string, emails: string[], mfa_config: object): Resource {
  return {
    id,
    name,
    decision: "allow",
    include: emails.map((email) => ({ email: { email } })),
    exclude: [],
    require: [],
    session_duration: "24h",
    mfa_config,
    reusable: true,
  };
}
