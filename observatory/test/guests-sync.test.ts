import { beforeEach, describe, expect, it } from "vitest";
import { type AccessSettings, type PendingRevocation, syncGuests } from "../server/guests-sync.ts";
import type { Guest, GuestsState } from "../shared/guests.ts";
import { FakeCloudflare, OWNER } from "./fake-cloudflare.ts";

const NOW = Date.parse("2026-10-04T12:00:00Z");
const HOUR = 60 * 60 * 1000;

const SETTINGS: AccessSettings = {
  domain: "example.com",
  ownerEmail: OWNER,
  ownerPolicy: "Nebula owner",
  guestsEnrollmentPolicy: "Nebula guests, MFA enrollment",
  guestsPlaceholder: "nobody@nebula.invalid",
  sessionDuration: "24h",
  mfa: { allowedAuthenticators: ["totp", "biometrics", "security_key"], sessionDuration: "24h" },
};

const ALICE = "alice@client.example";
const BOB = "bob@friend.example";

let cloudflare: FakeCloudflare;
let pending: PendingRevocation[];
let previews: Map<string, string[]>;

beforeEach(() => {
  cloudflare = new FakeCloudflare();
  pending = [];
  previews = new Map([
    ["shop", ["shop.example.com", "shop-api.example.com"]],
    ["blog", ["blog.example.com"]],
    ["notes", []],
  ]);
});

function guest(email: string, protos: string[], expiresAt: string | null = null): Guest {
  return { email, protos, expiresAt };
}

function sync(state: GuestsState, now = NOW) {
  return syncGuests(cloudflare, {
    state,
    previews,
    now,
    settings: SETTINGS,
    pending,
    savePending: (list) => {
      pending = structuredClone(list);
    },
  });
}

const app = (proto: string) => cloudflare.apps.find((candidate) => candidate.name === `Nebula Proto: ${proto}`);
const guestsPolicy = (proto: string) => `Nebula Proto guests: ${proto}`;
const hasPolicy = (proto: string) => cloudflare.policies.some((candidate) => candidate.name === guestsPolicy(proto));
const user = (email: string) => cloudflare.users.find((candidate) => candidate.email === email);

/** Everything that is not an object of the sync, but the emails of the Guests enrollment policy. */
function foreign(snapshot: ReturnType<FakeCloudflare["snapshot"]>) {
  const ours = (name: unknown) => String(name).startsWith("Nebula Proto");
  return {
    apps: snapshot.apps.filter((candidate) => !ours(candidate.name)),
    policies: snapshot.policies
      .filter((candidate) => !ours(candidate.name))
      .map((candidate) => (candidate.name === SETTINGS.guestsEnrollmentPolicy ? { ...candidate, include: "emails" } : candidate)),
  };
}

describe("the sync of the Guests with Cloudflare Access", () => {
  it("creates an application per shared Proto, with every hostname of its Previews and both policies", async () => {
    await sync({ guests: [guest(ALICE, ["shop"]), guest(BOB, ["shop", "blog"])], protos: {} });

    const shop = app("shop")!;
    expect(shop).toMatchObject({
      type: "self_hosted",
      domain: "shop-api.example.com",
      self_hosted_domains: ["shop-api.example.com", "shop.example.com"],
      allowed_idps: ["otp-id"],
      auto_redirect_to_identity: true,
      app_launcher_visible: false,
    });
    // The owner first, with MFA; then the Guests of the Proto, with the email code only.
    expect((shop.policies as { name: string; precedence: number }[]).map((p) => [p.name, p.precedence])).toEqual([
      ["Nebula owner", 1],
      [guestsPolicy("shop"), 2],
    ]);
    expect(cloudflare.emails(guestsPolicy("shop"))).toEqual([ALICE, BOB]);
    expect(cloudflare.policies.find((p) => p.name === guestsPolicy("shop"))).toMatchObject({
      decision: "allow",
      session_duration: "24h",
      mfa_config: { mfa_disabled: true },
    });
    expect(app("blog")!.self_hosted_domains).toEqual(["blog.example.com"]);
    expect(cloudflare.emails(guestsPolicy("blog"))).toEqual([BOB]);
  });

  it("changes nothing on a second run", async () => {
    const state = { guests: [guest(ALICE, ["shop"]), guest(BOB, ["blog"])], protos: { blog: { requireMfa: true } } };
    await sync(state);
    cloudflare.calls = [];
    await sync(state);
    expect(cloudflare.writes()).toEqual([]);
  });

  it("never touches the objects it did not create, the wildcard and the policies of cloudflare.yml included", async () => {
    const before = foreign(cloudflare.snapshot());
    await sync({ guests: [guest(ALICE, ["shop"]), guest(BOB, ["blog"])], protos: { blog: { requireMfa: true } } });
    await sync({ guests: [], protos: {} });
    expect(foreign(cloudflare.snapshot())).toEqual(before);
    // Only its own objects, and the Guests enrollment policy, are written.
    const written = new Set(cloudflare.writes().map((call) => call.path.split("/").slice(0, 2).join("/")));
    for (const path of written) {
      expect(path).toMatch(/^(apps|policies|organizations\/revoke_user|users)/);
    }
    for (const id of ["wildcard-app", "launcher-app", "foreign-app", "owner-policy", "owner-enrollment", "foreign-policy"]) {
      expect(cloudflare.writes().some((call) => call.path.includes(id))).toBe(false);
    }
  });

  it("follows the Previews of a shared Proto as they are added and removed", async () => {
    const state = { guests: [guest(ALICE, ["shop"])], protos: {} };
    await sync(state);
    previews.set("shop", ["shop.example.com", "shop-api.example.com", "shop-admin.example.com"]);
    await sync(state);
    expect(app("shop")!.self_hosted_domains).toEqual(["shop-admin.example.com", "shop-api.example.com", "shop.example.com"]);
    previews.set("shop", ["shop.example.com"]);
    await sync(state);
    expect(app("shop")!.self_hosted_domains).toEqual(["shop.example.com"]);
  });

  it("keeps out a hostname that is not a Preview of the domain", async () => {
    previews.set("shop", ["shop.example.com", "example.com", "*.example.com", "a.b.example.com", "shop.other.example"]);
    await sync({ guests: [guest(ALICE, ["shop"])], protos: {} });
    expect(app("shop")!.self_hosted_domains).toEqual(["shop.example.com"]);
  });

  it("gives no application to a Proto without a Preview, nor to a deleted one", async () => {
    await sync({ guests: [guest(ALICE, ["notes", "gone"])], protos: {} });
    expect(cloudflare.appsNamed("Nebula Proto")).toEqual([]);
    expect(hasPolicy("notes") || hasPolicy("gone")).toBe(false);
  });

  it("deletes the application of a Proto left without a Guest, and its policy", async () => {
    await sync({ guests: [guest(ALICE, ["shop", "blog"])], protos: {} });
    await sync({ guests: [guest(ALICE, ["blog"])], protos: {} });
    expect(app("shop")).toBeUndefined();
    expect(hasPolicy("shop")).toBe(false);
    expect(app("blog")).toBeDefined();
  });

  it("deletes the application of a Proto whose last Preview went, and cuts its Guests", async () => {
    const state = { guests: [guest(ALICE, ["shop"])], protos: {} };
    await sync(state);
    cloudflare.login(ALICE, "Nebula Proto: shop");
    previews.set("shop", []);
    await sync(state);
    expect(app("shop")).toBeUndefined();
    expect(user(ALICE)).toBeUndefined();
  });

  it("takes a removed Guest out of the policies, ends its sessions and removes it from the organization", async () => {
    await sync({ guests: [guest(ALICE, ["shop", "blog"]), guest(BOB, ["shop"])], protos: {} });
    cloudflare.login(ALICE, "Nebula Proto: shop", "Nebula Proto: blog");
    cloudflare.login(BOB, "Nebula Proto: shop");

    const report = await sync({ guests: [guest(BOB, ["shop"])], protos: {} });

    expect(cloudflare.emails(guestsPolicy("shop"))).toEqual([BOB]);
    expect(app("blog")).toBeUndefined();
    expect(user(ALICE)).toBeUndefined();
    expect(user(BOB)!.sessions).toEqual(["Nebula Proto: shop"]);
    // Out of the policies first: a session revoked before could open again.
    const writes = cloudflare.writes().map((call) => `${call.method} ${call.path.split("/")[0]}`);
    expect(writes.indexOf("POST organizations")).toBeGreaterThan(writes.lastIndexOf("PUT policies"));
    expect(report).toEqual({ expired: [], revoked: [ALICE], removed: [ALICE] });
    expect(pending).toEqual([]);
  });

  it("ends every session of a Guest that loses one Proto, but keeps it in the organization", async () => {
    await sync({ guests: [guest(ALICE, ["shop", "blog"])], protos: {} });
    cloudflare.login(ALICE, "Nebula Proto: shop", "Nebula Proto: blog");

    const report = await sync({ guests: [guest(ALICE, ["blog"])], protos: {} });

    expect(user(ALICE)!.sessions).toEqual([]);
    expect(report).toEqual({ expired: [], revoked: [ALICE], removed: [] });
    expect(cloudflare.emails(guestsPolicy("blog"))).toEqual([ALICE]);
  });

  it("cuts a Guest at the end of its access, without anyone acting, and tells it expired", async () => {
    const state = { guests: [guest(ALICE, ["shop"], new Date(NOW + HOUR).toISOString()), guest(BOB, ["shop"])], protos: {} };
    await sync(state);
    cloudflare.login(ALICE, "Nebula Proto: shop");

    const before = await sync(state, NOW + HOUR - 1);
    expect(before.expired).toEqual([]);
    const report = await sync(state, NOW + HOUR);

    expect(cloudflare.emails(guestsPolicy("shop"))).toEqual([BOB]);
    expect(user(ALICE)).toBeUndefined();
    expect(report).toEqual({ expired: [ALICE], revoked: [ALICE], removed: [ALICE] });
    // Told once: the next run finds it cut already.
    expect((await sync(state, NOW + 2 * HOUR)).expired).toEqual([]);
  });

  it("asks a second factor of the Guests of a Proto that requires it, and lets them enroll it", async () => {
    await sync({ guests: [guest(ALICE, ["shop"]), guest(BOB, ["blog"])], protos: { shop: { requireMfa: true } } });

    expect(cloudflare.policies.find((p) => p.name === guestsPolicy("shop"))!.mfa_config).toEqual({
      mfa_disabled: false,
      allowed_authenticators: SETTINGS.mfa.allowedAuthenticators,
      session_duration: "24h",
    });
    expect(cloudflare.policies.find((p) => p.name === guestsPolicy("blog"))!.mfa_config).toEqual({ mfa_disabled: true });
    expect(cloudflare.emails(SETTINGS.guestsEnrollmentPolicy)).toEqual([ALICE]);
    // The App Launcher and its policies stay attached as cloudflare.yml left them.
    const launcher = cloudflare.apps.find((candidate) => candidate.id === "launcher-app")!;
    expect((launcher.policies as { id: string }[]).map((p) => p.id)).toEqual(["owner-enrollment", "guests-enrollment"]);

    await sync({ guests: [guest(ALICE, ["shop"]), guest(BOB, ["blog"])], protos: {} });
    expect(cloudflare.emails(SETTINGS.guestsEnrollmentPolicy)).toEqual([SETTINGS.guestsPlaceholder]);
    expect(cloudflare.policies.find((p) => p.name === guestsPolicy("shop"))!.mfa_config).toEqual({ mfa_disabled: true });
  });

  it("never lets the owner in as a Guest, nor cuts it", async () => {
    await sync({ guests: [guest(OWNER, ["shop"]), guest(ALICE, ["shop"])], protos: { shop: { requireMfa: true } } });
    expect(cloudflare.emails(guestsPolicy("shop"))).toEqual([ALICE]);
    expect(cloudflare.emails(SETTINGS.guestsEnrollmentPolicy)).toEqual([ALICE]);
    await sync({ guests: [], protos: {} });
    expect(user(OWNER)!.sessions).toEqual(["Nebula Previews"]);
  });

  it("compares the emails in lowercase", async () => {
    await sync({ guests: [guest(" Alice@Client.example ", ["shop"]), guest(ALICE, ["blog"])], protos: {} });
    expect(cloudflare.emails(guestsPolicy("shop"))).toEqual([ALICE]);
    cloudflare.calls = [];
    await sync({ guests: [guest(ALICE, ["shop", "blog"])], protos: {} });
    expect(cloudflare.writes()).toEqual([]);
  });

  it("ends the sessions at the next run when it stopped between the policies and the revocation", async () => {
    await sync({ guests: [guest(ALICE, ["shop"]), guest(BOB, ["shop"])], protos: {} });
    cloudflare.login(ALICE, "Nebula Proto: shop");
    cloudflare.failing = (call) => call.path.startsWith("organizations/revoke_user");

    await expect(sync({ guests: [guest(BOB, ["shop"])], protos: {} })).rejects.toThrow("revoke_user");
    expect(cloudflare.emails(guestsPolicy("shop"))).toEqual([BOB]);
    expect(pending).toEqual([{ email: ALICE, expired: false }]);

    cloudflare.failing = null;
    const report = await sync({ guests: [guest(BOB, ["shop"])], protos: {} });
    expect(report.revoked).toEqual([ALICE]);
    expect(user(ALICE)).toBeUndefined();
    expect(pending).toEqual([]);
  });

  it("keeps in the organization a Guest cut before, then invited again before the revocation", async () => {
    pending = [{ email: ALICE, expired: false }];
    cloudflare.login(ALICE, "Nebula Proto: shop");
    const report = await sync({ guests: [guest(ALICE, ["shop"])], protos: {} });
    expect(report).toEqual({ expired: [], revoked: [ALICE], removed: [] });
    expect(user(ALICE)).toBeDefined();
  });

  it("revokes nothing of a Guest that never logged in", async () => {
    await sync({ guests: [guest(ALICE, ["shop"])], protos: {} });
    const report = await sync({ guests: [], protos: {} });
    expect(report).toEqual({ expired: [], revoked: [], removed: [] });
    expect(cloudflare.writes().some((call) => call.path.startsWith("organizations/"))).toBe(false);
  });

  it("recreates the applications from the state alone, as after a restore", async () => {
    const state = { guests: [guest(ALICE, ["shop"]), guest(BOB, ["blog"])], protos: { blog: { requireMfa: true } } };
    await sync(state);
    // A new account, as cloudflare.yml sets it up: none of the objects of the sync.
    cloudflare = new FakeCloudflare();
    await sync(state);
    expect(app("shop")).toBeDefined();
    expect(cloudflare.emails(guestsPolicy("blog"))).toEqual([BOB]);
    expect(cloudflare.emails(SETTINGS.guestsEnrollmentPolicy)).toEqual([BOB]);
  });

  it("refuses to run when a policy of cloudflare.yml is missing", async () => {
    cloudflare.policies = cloudflare.policies.filter((p) => p.name !== "Nebula owner");
    await expect(sync({ guests: [guest(ALICE, ["shop"])], protos: {} })).rejects.toThrow("Nebula owner");
    expect(cloudflare.writes()).toEqual([]);
  });

  it("removes a second application of the same Proto", async () => {
    await sync({ guests: [guest(ALICE, ["shop"])], protos: {} });
    cloudflare.apps.push({ ...structuredClone(app("shop")!), id: "duplicate" });
    await sync({ guests: [guest(ALICE, ["shop"])], protos: {} });
    expect(cloudflare.appsNamed("Nebula Proto: shop")).toHaveLength(1);
  });
});
