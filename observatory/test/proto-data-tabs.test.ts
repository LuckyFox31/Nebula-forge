import { describe, expect, it } from "vitest";
import type { Blueprint } from "../shared/blueprint.ts";
import type { Volume } from "../shared/docker.ts";
import type { ProtoEnv } from "../shared/env.ts";
import type { Guest } from "../shared/guests.ts";
import {
  CHART_SKETCHES,
  VOLUME_BAR_CELLS,
  blueprintFigures,
  chartSketch,
  guestTerm,
  otherProtos,
  variableRows,
  volumeBars,
  volumeUse,
} from "../src/lib/proto-data-tabs.ts";

// The tabs Volumes, Sharing, Variables and Charts of a Proto (#206): the line under a volume and its bar, the term of
// a Guest, the rows of the .env with the modes of the Blueprint, the figures of the Blueprint card, the drawing of a Chart.

const NOW = Date.parse("2026-10-24T12:00:00Z");
const volume = (name: string, size: number | null, containers: [string, string][] = []): Volume => ({
  name,
  proto: "shop",
  size,
  status: "used",
  containers: containers.map(([container, state]) => ({ name: container, state })),
});
const env = (variables: [string, boolean][]): ProtoEnv => ({
  proto: "shop",
  path: "/home/dev/protos/shop/.env",
  sha256: "abc",
  variables: variables.map(([name, empty]) => ({ name, empty })),
  changed: null,
  restart_needed: false,
});
const blueprint = (variables: [string, "provide" | "generate" | "default"][]): Blueprint => ({
  version: 1,
  env: variables.map(([name, mode]) => ({ name, description: null, mode, default: mode === "default" ? "info" : null })),
  mcp_tokens: [],
  previews: [],
  pulsars: [],
  memory_max: null,
  privileged: null,
});

describe("volumes of a Proto", () => {
  it("tell their containers, and running when one of them runs", () => {
    expect(volumeUse(volume("shop_db", 1, [["shop-db-1", "exited"], ["shop-db-2", "running"]]))).toEqual({
      containers: ["shop-db-1", "shop-db-2"],
      state: "running",
    });
    expect(volumeUse(volume("shop_db", 1, [["shop-db-1", "exited"]]))).toEqual({ containers: ["shop-db-1"], state: "exited" });
    expect(volumeUse(volume("shop_cache", 1))).toEqual({ containers: [], state: null });
  });

  it("light their bar against the largest one, at least one square, none for an unknown size", () => {
    const bars = volumeBars([volume("db", 1_480_000_000), volume("uploads", 326_000_000), volume("tiny", 1), volume("odd", null)]);
    expect(bars).toEqual({ db: VOLUME_BAR_CELLS, uploads: 2, tiny: 1, odd: 0 });
    expect(volumeBars([])).toEqual({});
  });
});

describe("Guests of a Proto", () => {
  it("have a term: permanent, until its end, or ended", () => {
    const guest = (expiresAt: string | null): Guest => ({ email: "guest@example.com", protos: ["shop"], expiresAt });
    expect(guestTerm(guest(null), NOW)).toEqual({ kind: "permanent" });
    expect(guestTerm(guest("2026-10-30T21:42:00Z"), NOW)).toEqual({ kind: "until", at: Date.parse("2026-10-30T21:42:00Z") });
    expect(guestTerm(guest("2026-10-24T12:00:00Z"), NOW)).toEqual({ kind: "ended", at: NOW });
  });

  it("tell the other Protos they open, sorted", () => {
    const guest: Guest = { email: "guest@example.com", protos: ["sketch", "shop", "blog"], expiresAt: null };
    expect(otherProtos(guest, "shop")).toEqual(["blog", "sketch"]);
    expect(otherProtos({ ...guest, protos: ["shop"] }, "shop")).toEqual([]);
  });
});

describe("variables of a Proto", () => {
  it("follow the .env, with the mode of the Blueprint, then what it declares that the .env lacks", () => {
    const rows = variableRows(
      env([["DATABASE_URL", false], ["SMTP_HOST", false], ["LOG_LEVEL", true]]),
      blueprint([["DATABASE_URL", "provide"], ["LOG_LEVEL", "default"], ["ADMIN_EMAIL", "provide"]]),
    );
    expect(rows).toEqual([
      { name: "DATABASE_URL", mode: "provide", state: "set" },
      { name: "SMTP_HOST", mode: null, state: "set" },
      { name: "LOG_LEVEL", mode: "default", state: "empty" },
      { name: "ADMIN_EMAIL", mode: "provide", state: "missing" },
    ]);
  });

  it("are none until the .env is read, and the .env alone without a Blueprint", () => {
    expect(variableRows(null, blueprint([["A", "provide"]]))).toEqual([]);
    expect(variableRows(env([["A", false]]), null)).toEqual([{ name: "A", mode: null, state: "set" }]);
  });

  it("give the Blueprint card the declared ones and those not declared yet", () => {
    expect(blueprintFigures(blueprint([["A", "provide"], ["B", "generate"], ["Z", "provide"]]), env([["A", false], ["C", false], ["D", true]]))).toEqual({
      declared: 3,
      undeclared: 2,
    });
    expect(blueprintFigures(null, null)).toEqual({ declared: 0, undeclared: 0 });
  });
});

describe("Charts of a Proto", () => {
  it("get the same drawing for the same name, one of the drawings", () => {
    const names = ["architecture", "checkout-flow", "data-model", "a", "z9"];
    for (const name of names) {
      expect(chartSketch(name)).toBe(chartSketch(name));
      expect(chartSketch(name)).toBeGreaterThanOrEqual(0);
      expect(chartSketch(name)).toBeLessThan(CHART_SKETCHES);
    }
    expect(new Set(names.map(chartSketch)).size).toBeGreaterThan(1);
  });
});
