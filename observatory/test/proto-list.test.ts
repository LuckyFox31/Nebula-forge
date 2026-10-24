// The list of the Protos (ticket #203): which filter shows each Proto, how many each filter holds, and what turns a row
// to attention, read from what nebula proto list --json says alone.
import { describe, expect, it } from "vitest";
import type { Proto, ProtoMemory } from "../shared/protos.ts";
import { brokenServices, inProtoFilter, listedProtos, needsAttention, protoFilterCounts, protoState, sessionTone } from "../src/lib/proto-list.ts";
import { proto as cliProto } from "./fake-nebula.ts";

const GIB = 2 ** 30;
const memory = (used: number | null, limit = 4 * GIB, kills = 0): ProtoMemory => ({ limit, custom: false, default: limit, used, oom_kills: kills });

/** A Proto as the API serves it, quiet unless told otherwise. */
function proto(fields: Partial<Proto> = {}): Proto {
  return {
    ...cliProto(),
    codeServerUrl: "https://code.example.com/shop/",
    code_server: "stopped",
    privileged: false,
    privileged_request: null,
    memory: memory(1 * GIB),
    restartNeeded: false,
    ...fields,
  } as Proto;
}

// The six Protos of the mockup: two need attention (atlas runs in part with a request, notes is near its ceiling).
const shop = proto({ name: "shop" });
const atlas = proto({
  name: "atlas",
  status: "partial",
  services: [
    { name: "api", state: "running", health: null },
    { name: "tiles", state: "exited", health: null },
  ],
  privileged_request: { reason: "GPU", origin: "session", at: "2026-10-24T08:00:00Z" },
});
const firstLight = proto({ name: "first-light" });
const notes = proto({ name: "notes", memory: memory(1.84 * GIB, 2 * GIB) });
const sketch = proto({ name: "sketch", restartNeeded: true });
const blog = proto({
  name: "blog",
  status: "stopped",
  services: [
    { name: "web", state: "exited", health: null },
    { name: "db", state: "exited", health: null },
  ],
  memory: memory(null),
});
const all = [shop, atlas, firstLight, notes, sketch, blog];

describe("the filters of the list of the Protos", () => {
  it("counts each filter as the mockup does", () => {
    expect(protoFilterCounts(all)).toEqual({ all: 6, running: 5, attention: 2, stopped: 1 });
  });

  it("shows under Running the Protos that run in part too", () => {
    expect(listedProtos(all, "running", "").map((each) => each.name)).toEqual(["shop", "atlas", "first-light", "notes", "sketch"]);
    expect(listedProtos(all, "stopped", "").map((each) => each.name)).toEqual(["blog"]);
    expect(listedProtos(all, "attention", "").map((each) => each.name)).toEqual(["atlas", "notes"]);
  });

  it("keeps the counts whatever is typed, and filters the rows by name", () => {
    expect(listedProtos(all, "all", "  SH ").map((each) => each.name)).toEqual(["shop"]);
    expect(listedProtos(all, "attention", "s").map((each) => each.name)).toEqual(["atlas", "notes"]);
    expect(listedProtos(all, "stopped", "shop")).toEqual([]);
  });

  it("counts nothing without a Proto", () => {
    expect(protoFilterCounts([])).toEqual({ all: 0, running: 0, attention: 0, stopped: 0 });
  });
});

describe("what needs the attention of the owner", () => {
  it("leaves a quiet Proto alone, a restart of its session needed or not", () => {
    expect(needsAttention(shop)).toBe(false);
    expect(needsAttention(sketch)).toBe(false);
    expect(needsAttention(blog)).toBe(false);
  });

  it("takes a request, a Proto in part and an unreadable one", () => {
    expect(needsAttention(proto({ privileged_request: atlas.privileged_request }))).toBe(true);
    expect(needsAttention(proto({ status: "partial" }))).toBe(true);
    const unreadable = proto({ error: "yaml: line 3", status: "stopped", services: [] });
    expect(needsAttention(unreadable)).toBe(true);
    expect(protoState(unreadable)).toBe("unreadable");
    expect(protoState(atlas)).toBe("partial");
  });

  it("takes a Proto from 90 % of its ceiling on, not just under it, and one whose process was killed by it", () => {
    expect(needsAttention(proto({ memory: memory(0.9 * 2 * GIB, 2 * GIB) }))).toBe(true);
    expect(needsAttention(proto({ memory: memory(0.89 * 2 * GIB, 2 * GIB) }))).toBe(false);
    expect(needsAttention(proto({ memory: memory(0.2 * GIB, 2 * GIB, 1) }))).toBe(true);
    expect(needsAttention(proto({ memory: null }))).toBe(false);
  });

  it("takes an unhealthy or stopped service of a running Proto, never those of a stopped one", () => {
    const unhealthy = proto({ services: [{ name: "api", state: "running", health: "unhealthy" }] });
    expect(brokenServices(unhealthy).map((service) => service.name)).toEqual(["api"]);
    expect(needsAttention(unhealthy)).toBe(true);
    expect(brokenServices(blog)).toEqual([]);
    expect(inProtoFilter(unhealthy, "running")).toBe(true);
  });
});

describe("the session of a row", () => {
  it("is live when active, bad when failed, muted otherwise", () => {
    expect(sessionTone("active")).toBe("ok");
    expect(sessionTone("failed")).toBe("bad");
    expect(sessionTone("inactive")).toBe("mute");
    expect(sessionTone("activating")).toBe("mute");
  });
});
