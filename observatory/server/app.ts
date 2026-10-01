import { getConnInfo } from "@hono/node-server/conninfo";
import { serveStatic } from "@hono/node-server/serve-static";
import { type Context, Hono, type MiddlewareHandler } from "hono";
import { deleteCookie, getCookie, setCookie } from "hono/cookie";
import { secureHeaders } from "hono/secure-headers";
import { changesSomething, CSRF_HEADER } from "../shared/csrf.ts";
import { verifyPassword } from "./password.ts";
import { sameToken, SESSION_LIFETIME_MS, type Session, type Store } from "./store.ts";

// __Host-: the browser only keeps it when Secure, for the whole site and this host only.
const SESSION_COOKIE = "__Host-observatory_session";
const MAX_FAILURES = 5;
const FAILURE_WINDOW_MS = 15 * 60 * 1000;

export interface AppOptions {
  store: Store;
  /** scrypt digest of the password (ADR 0017). */
  passwordDigest: string;
  now?: () => number;
  /**
   * The address the connection comes from, never a header: Traefik for every Device, or a container
   * of the proxy network that reaches the Observatory directly (ADR 0017).
   */
  remoteAddress?: (c: Context) => string;
  /** The built interface (dist/public): served for every route but /api. */
  publicDir?: string;
}

type Env = { Variables: { session: Session; ended: boolean } };

export function createApp({ store, passwordDigest, now = Date.now, remoteAddress = connectionAddress, publicDir }: AppOptions) {
  const app = new Hono<Env>();

  app.use(
    secureHeaders({
      contentSecurityPolicy: {
        defaultSrc: ["'self'"],
        scriptSrc: ["'self'"],
        styleSrc: ["'self'", "'unsafe-inline'"],
        imgSrc: ["'self'", "data:"],
        connectSrc: ["'self'"],
        frameAncestors: ["'none'"],
        baseUri: ["'none'"],
        formAction: ["'self'"],
      },
      xFrameOptions: "DENY",
      referrerPolicy: "no-referrer",
    }),
  );

  const api = new Hono<Env>();

  api.onError((error, c) => {
    console.error(error);
    return c.json({ error: "Internal error." }, 500);
  });

  // A request that changes something must come from the Observatory itself: a browser sends the
  // Origin of the page on these requests, and another site cannot forge it.
  api.use(async (c, next) => {
    const origin = c.req.header("Origin");
    if (changesSomething(c.req.method) && origin !== undefined) {
      let host: string | null = null;
      try {
        host = new URL(origin).host;
      } catch {
        // An Origin of "null" (sandboxed frame, privacy redirect) is no URL: refused.
      }
      if (host !== c.req.header("Host")) return c.json({ error: "Cross-site request refused." }, 403);
    }
    await next();
  });

  api.post("/login", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { password?: unknown } | null;
    if (typeof body?.password !== "string" || body.password.length === 0) {
      return c.json({ error: "Type the password." }, 400);
    }
    // Counted per address: a Preview that reaches the Observatory directly only blocks itself, never
    // the Devices, which all come through Traefik.
    const address = remoteAddress(c);
    const time = now();
    const failures = store.failuresSince(address, time - FAILURE_WINDOW_MS);
    if (failures.length >= MAX_FAILURES) {
      const retryAfter = Math.ceil((failures[failures.length - MAX_FAILURES]! + FAILURE_WINDOW_MS - time) / 1000);
      c.header("Retry-After", String(Math.max(retryAfter, 1)));
      return c.json({ error: `Too many failed attempts. Try again in ${Math.ceil(retryAfter / 60)} minutes.` }, 429);
    }
    // Counted before the check, which takes time: attempts made at the same time are counted too.
    store.recordFailure(address, time);
    if (!(await verifyPassword(body.password, passwordDigest))) {
      return c.json({ error: "Wrong password." }, 401);
    }
    store.clearFailures(address);
    const { token, csrfToken } = store.createSession(now());
    setSessionCookie(c, token);
    return c.json({ csrfToken });
  });

  // Everything else needs a session, and a request that changes something its CSRF token.
  api.use(async (c, next) => {
    const token = getCookie(c, SESSION_COOKIE);
    const session = token ? store.touchSession(token, now()) : null;
    if (!session) return c.json({ error: "Not logged in." }, 401);
    if (changesSomething(c.req.method) && !sameToken(c.req.header(CSRF_HEADER) ?? "", session.csrfToken)) {
      return c.json({ error: "Missing or wrong CSRF token." }, 403);
    }
    c.set("session", session);
    await next();
    // Sliding: every request keeps the session for SESSION_LIFETIME_MS more, unless it ended it.
    if (!c.get("ended")) setSessionCookie(c, token!);
  });

  api.get("/session", (c) => c.json({ csrfToken: c.get("session").csrfToken }));

  api.post("/logout", (c) => {
    store.deleteSession(c.get("session").id);
    return endSession(c);
  });

  // Ends the sessions of every Device: a lost phone is logged out.
  api.post("/logout-all", (c) => {
    store.deleteAllSessions();
    return endSession(c);
  });

  api.all("*", (c) => c.json({ error: "Not found." }, 404));

  app.route("/api", api);

  if (publicDir) {
    // Built files have the digest of their content in their name: the browser keeps them.
    app.use("/assets/*", cacheControl("public, max-age=31536000, immutable"), serveStatic({ root: publicDir }));
    const page = [cacheControl("no-cache"), serveStatic({ root: publicDir, path: "index.html" })] as const;
    app.get("/", ...page);
    app.use(serveStatic({ root: publicDir, index: "" }));
    // Every other route is one of the interface (Vue Router): the same page.
    app.get("*", ...page);
  }
  return app;
}

/** Clears the cookie of a session that was just ended, and keeps the sliding refresh from setting it again. */
function endSession(c: Context<Env>) {
  c.set("ended", true);
  deleteCookie(c, SESSION_COOKIE, { path: "/", secure: true });
  return c.body(null, 204);
}

function connectionAddress(c: Context): string {
  return getConnInfo(c).remote.address ?? "unknown";
}

function cacheControl(value: string): MiddlewareHandler {
  return async (c, next) => {
    await next();
    if (c.res.ok) c.header("Cache-Control", value);
  };
}

function setSessionCookie(c: Parameters<typeof setCookie>[0], token: string) {
  setCookie(c, SESSION_COOKIE, token, {
    path: "/",
    secure: true,
    httpOnly: true,
    sameSite: "Strict",
    maxAge: SESSION_LIFETIME_MS / 1000,
  });
}
