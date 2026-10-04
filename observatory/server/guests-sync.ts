import { type GuestsState, isActive, normalizeEmail } from "../shared/guests.ts";
import { type CloudflareApi, CloudflareError } from "./cloudflare.ts";

// The sync of the Guests with Cloudflare Access (ADR 0020): from the state file and the Previews of
// the Protos, it computes the objects Access should hold, and applies the differences. One
// application per shared Proto, with every hostname of its Previews, carrying the reusable policy of
// the owner (with MFA) and a policy of the Guests of that Proto; and the emails of the Guests asked
// for MFA, in the enrollment policy of the Guests on the App Launcher. It runs again and again with
// the same result, and touches nothing else: neither the wildcard application nor any object of
// playbooks/cloudflare.yml, but the emails of that enrollment policy.

/** The names of its own objects begin so: never a name of playbooks/cloudflare.yml. */
export const APP_PREFIX = "Nebula Proto: ";
export const POLICY_PREFIX = "Nebula Proto guests: ";
/** Lists of Access come in pages this large: one page holds them all, or the sync refuses to guess. */
const PAGE = "per_page=1000";

/** What playbooks/cloudflare.yml set up, that the sync reads or follows (observatory role). */
export interface AccessSettings {
  /** The domain of the Previews: only <subdomain>.<domain> goes in an application. */
  domain: string;
  /** Never a Guest: the owner always comes in through its own policy. */
  ownerEmail: string;
  /** The reusable policy of the owner, attached first to each application. */
  ownerPolicy: string;
  /** The policy of the App Launcher where the Guests asked for MFA enroll it: the sync writes its emails only. */
  guestsEnrollmentPolicy: string;
  /** The email that enrollment policy lets in when no Guest is asked for MFA: a policy must let someone in. */
  guestsPlaceholder: string;
  sessionDuration: string;
  mfa: { allowedAuthenticators: string[]; sessionDuration: string };
}

/**
 * A Guest out of a policy, whose sessions are still to end. Written before it leaves the policy: a
 * sync that stops half way ends them at the next run. expired: it left because its access ended.
 */
export interface PendingRevocation {
  email: string;
  expired: boolean;
}

export interface SyncInput {
  state: GuestsState;
  /** The hostnames of the Previews of every Proto that exists, by name. */
  previews: Map<string, string[]>;
  now: number;
  settings: AccessSettings;
  /** The revocations a previous run left to do. */
  pending: PendingRevocation[];
  /** Keeps the revocations still to do, before the policies change and after each one. */
  savePending(pending: PendingRevocation[]): void;
}

/** The emails cut at their end, those whose sessions were ended, and those removed from the organization. */
export interface SyncReport {
  expired: string[];
  revoked: string[];
  removed: string[];
}

type Resource = Record<string, unknown> & { id: string; name?: string };

/** What Access should hold for a shared Proto. */
interface WantedProto {
  emails: string[];
  requireMfa: boolean;
  hosts: string[];
}

export async function syncGuests(api: CloudflareApi, input: SyncInput): Promise<SyncReport> {
  const { settings } = input;
  const [apps, policies, providers] = await Promise.all([
    list(api, "apps"),
    list(api, "policies"),
    list(api, "identity_providers"),
  ]);
  const owner = single(policies, (p) => p.name === settings.ownerPolicy, `the Access policy ${settings.ownerPolicy}`);
  const enrollment = single(
    policies,
    (p) => p.name === settings.guestsEnrollmentPolicy,
    `the Access policy ${settings.guestsEnrollmentPolicy}`,
  );
  const otp = single(providers, (p) => p.type === "onetimepin", "the one-time PIN login method");

  const wanted = wantedProtos(input);
  const wantedEnrollment = enrollmentEmails(wanted);
  const ownApps = apps.filter((app) => app.name?.startsWith(APP_PREFIX));
  const ownPolicies = policies.filter((policy) => policy.name?.startsWith(POLICY_PREFIX));

  // Who loses an access: noted before any policy changes.
  const lost = new Set<string>();
  for (const policy of ownPolicies) {
    const keep = new Set(wanted.get(policy.name!.slice(POLICY_PREFIX.length))?.emails ?? []);
    for (const email of emailsOf(policy)) if (!keep.has(email)) lost.add(email);
  }
  for (const email of emailsOf(enrollment)) if (!wantedEnrollment.includes(email)) lost.add(email);
  lost.delete(normalizeEmail(settings.ownerEmail));
  lost.delete(normalizeEmail(settings.guestsPlaceholder));
  const pending = [...input.pending];
  for (const email of lost) {
    if (!pending.some((revocation) => revocation.email === email)) pending.push({ email, expired: hasExpired(input, email) });
  }
  if (pending.length !== input.pending.length) input.savePending(pending);

  // The policies of the Guests, then the applications that carry them.
  for (const [proto, want] of wanted) {
    const body = guestsPolicy(proto, want, settings);
    const found = ownPolicies.filter((policy) => policy.name === body.name);
    const policy = await upsert(api, "policies", found[0], body, samePolicy);
    const appBody = protoApp(proto, want, [owner.id, policy.id], otp.id, settings);
    const [app, ...duplicates] = ownApps.filter((candidate) => candidate.name === appBody.name);
    await upsert(api, "apps", app, appBody, sameApp);
    for (const extra of duplicates) await api.request("DELETE", `apps/${extra.id}`);
    for (const extra of found.slice(1)) await api.request("DELETE", `policies/${extra.id}`);
  }
  // A policy can only go once no application carries it.
  for (const app of ownApps) {
    if (!wanted.has(app.name!.slice(APP_PREFIX.length))) await api.request("DELETE", `apps/${app.id}`);
  }
  for (const policy of ownPolicies) {
    if (!wanted.has(policy.name!.slice(POLICY_PREFIX.length))) await api.request("DELETE", `policies/${policy.id}`);
  }
  const enrollmentBody = { ...writable(enrollment), include: includeOf(wantedEnrollment.length ? wantedEnrollment : [settings.guestsPlaceholder]) };
  await upsert(api, "policies", enrollment, enrollmentBody, samePolicy);

  // Then their sessions end: out of the policies, a session open before still passes (#94).
  const report: SyncReport = { expired: [], revoked: [], removed: [] };
  const staying = new Set([...[...wanted.values()].flatMap((want) => want.emails), ...wantedEnrollment]);
  while (pending.length > 0) {
    const revocation = pending[0]!;
    const users = await list(api, `users?email=${encodeURIComponent(revocation.email)}`);
    const matching = users.filter((user) => typeof user.email === "string" && normalizeEmail(user.email) === revocation.email);
    if (matching.length > 0) {
      await api.request("POST", "organizations/revoke_user", { email: revocation.email });
      report.revoked.push(revocation.email);
      // Out of every policy: it leaves the organization, which frees its seat.
      if (!staying.has(revocation.email)) {
        for (const user of matching) await api.request("DELETE", `users/${user.id}`);
        report.removed.push(revocation.email);
      }
    }
    if (revocation.expired) report.expired.push(revocation.email);
    pending.shift();
    input.savePending(pending);
  }
  return report;
}

/** The shared Protos: those that exist, with a Preview and an active Guest. */
function wantedProtos({ state, previews, now, settings }: SyncInput): Map<string, WantedProto> {
  const owner = normalizeEmail(settings.ownerEmail);
  const wanted = new Map<string, WantedProto>();
  for (const guest of state.guests) {
    const email = normalizeEmail(guest.email);
    if (!isActive(guest, now) || email === owner || email === "") continue;
    for (const proto of new Set(guest.protos)) {
      const hosts = (previews.get(proto) ?? []).filter((host) => isPreviewHost(host, settings.domain));
      if (hosts.length === 0) continue;
      const want = wanted.get(proto) ?? {
        emails: [],
        requireMfa: state.protos[proto]?.requireMfa === true,
        hosts: [...new Set(hosts)].sort(),
      };
      if (!want.emails.includes(email)) want.emails.push(email);
      wanted.set(proto, want);
    }
  }
  for (const want of wanted.values()) want.emails.sort();
  return wanted;
}

/** The Guests of the shared Protos that require MFA: they enroll it in the App Launcher. */
function enrollmentEmails(wanted: Map<string, WantedProto>): string[] {
  const emails = new Set([...wanted.values()].filter((want) => want.requireMfa).flatMap((want) => want.emails));
  return [...emails].sort();
}

/** Whether the email belongs to a Guest whose access ended, rather than one removed or moved. */
function hasExpired({ state, now }: SyncInput, email: string): boolean {
  const guests = state.guests.filter((guest) => normalizeEmail(guest.email) === email);
  return guests.length > 0 && guests.every((guest) => !isActive(guest, now));
}

/** <subdomain>.<domain>, as nebula proto expose writes them: never the domain nor a wildcard. */
function isPreviewHost(host: string, domain: string): boolean {
  const suffix = `.${domain}`;
  return host.endsWith(suffix) && /^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/.test(host.slice(0, -suffix.length));
}

function guestsPolicy(proto: string, want: WantedProto, settings: AccessSettings) {
  return {
    name: `${POLICY_PREFIX}${proto}`,
    decision: "allow",
    include: includeOf(want.emails),
    exclude: [],
    require: [],
    session_duration: settings.sessionDuration,
    mfa_config: want.requireMfa
      ? {
          mfa_disabled: false,
          allowed_authenticators: settings.mfa.allowedAuthenticators,
          session_duration: settings.mfa.sessionDuration,
        }
      : { mfa_disabled: true },
  };
}

function protoApp(proto: string, want: WantedProto, policyIds: string[], otpId: string, settings: AccessSettings) {
  return {
    name: `${APP_PREFIX}${proto}`,
    type: "self_hosted",
    domain: want.hosts[0],
    self_hosted_domains: want.hosts,
    session_duration: settings.sessionDuration,
    policies: policyIds.map((id, index) => ({ id, precedence: index + 1 })),
    allowed_idps: [otpId],
    auto_redirect_to_identity: true,
    app_launcher_visible: false,
  };
}

function includeOf(emails: string[]) {
  return emails.map((email) => ({ email: { email } }));
}

/** The emails a policy lets in, in lowercase; its other rules are not those of a Guest. */
function emailsOf(policy: Resource): string[] {
  const include = Array.isArray(policy.include) ? (policy.include as { email?: { email?: unknown } }[]) : [];
  return include.flatMap((rule) => (typeof rule.email?.email === "string" ? [normalizeEmail(rule.email.email)] : []));
}

/** The settings of a policy read from the API that a PUT takes back, without what Cloudflare computes. */
const POLICY_FIELDS = [
  "name",
  "decision",
  "include",
  "exclude",
  "require",
  "session_duration",
  "mfa_config",
  "approval_required",
  "approval_groups",
  "isolation_required",
  "purpose_justification_required",
  "purpose_justification_prompt",
];

function writable(policy: Resource): Record<string, unknown> {
  return Object.fromEntries(POLICY_FIELDS.filter((field) => field in policy).map((field) => [field, policy[field]]));
}

/** Creates the resource, or replaces it when its settings drifted; returns it. */
async function upsert(
  api: CloudflareApi,
  collection: "apps" | "policies",
  found: Resource | undefined,
  body: Record<string, unknown>,
  same: (actual: Resource, wanted: Record<string, unknown>) => boolean,
): Promise<Resource> {
  if (found === undefined) return (await api.request<Resource>("POST", collection, body)).result;
  if (same(found, body)) return found;
  return (await api.request<Resource>("PUT", `${collection}/${found.id}`, body)).result;
}

function samePolicy(actual: Resource, wanted: Record<string, unknown>): boolean {
  const { include, ...rest } = wanted;
  const sorted = (rules: unknown) => JSON.stringify([...(rules as unknown[])].map((rule) => JSON.stringify(rule)).sort());
  return hasSettings(actual, rest) && Array.isArray(actual.include) && sorted(actual.include) === sorted(include);
}

function sameApp(actual: Resource, wanted: Record<string, unknown>): boolean {
  const { policies, self_hosted_domains: hosts, ...rest } = wanted;
  const links = ((actual.policies as { id?: unknown; precedence?: unknown }[] | undefined) ?? [])
    .map((policy) => ({ id: policy.id, precedence: policy.precedence }))
    .sort((a, b) => Number(a.precedence) - Number(b.precedence));
  const actualHosts = Array.isArray(actual.self_hosted_domains) ? [...(actual.self_hosted_domains as string[])].sort() : null;
  return hasSettings(actual, rest) && hasSettings(links, policies) && hasSettings(actualHosts, hosts);
}

/**
 * Whether a resource read from the API already has the wanted settings, as cloudflare_has_settings of
 * the cloudflare role tells it: only the wanted fields count, at every level; lists in the same order.
 */
export function hasSettings(actual: unknown, wanted: unknown): boolean {
  if (Array.isArray(wanted)) {
    return Array.isArray(actual) && actual.length === wanted.length && wanted.every((item, i) => hasSettings(actual[i], item));
  }
  if (wanted !== null && typeof wanted === "object") {
    if (actual === null || typeof actual !== "object" || Array.isArray(actual)) return false;
    const record = actual as Record<string, unknown>;
    return Object.entries(wanted).every(([key, value]) => key in record && hasSettings(record[key], value));
  }
  return actual === wanted;
}

/** A whole list of Access: on a second page, an object could be missed, so the sync refuses. */
async function list(api: CloudflareApi, path: string): Promise<Resource[]> {
  const answer = await api.request<Resource[]>("GET", `${path}${path.includes("?") ? "&" : "?"}${PAGE}`);
  if ((answer.result_info?.total_pages ?? 1) > 1) {
    throw new CloudflareError(`access/${path.split("?")[0]} has more than one page: the sync does not guess`);
  }
  return answer.result;
}

/** The one resource that matches, or an error that names it. */
function single(resources: Resource[], match: (resource: Resource) => boolean, what: string): Resource {
  const found = resources.filter(match);
  if (found.length !== 1) {
    throw new CloudflareError(
      `${what} is ${found.length === 0 ? "missing" : `there ${found.length} times`}: run playbooks/cloudflare.yml from the Mac`,
    );
  }
  return found[0]!;
}
