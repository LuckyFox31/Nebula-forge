import { describe, expect, it } from "vitest";
import type { Guest } from "../shared/guests.ts";
import type { ProtoService } from "../shared/protos.ts";
import { PROTO_TABS, protoTabCounts, runningServices, serviceTone, sharingGuests, tabOf } from "../src/lib/proto-tabs.ts";

// The tabs of the page of a Proto (#204): their order, the tab of each route, the count beside each one, and the facts
// of its header (services running, the tone of a service).

const NOW = Date.parse("2026-10-24T12:00:00Z");
const service = (name: string, state = "running", health: string | null = null): ProtoService => ({ name, state, health });
const shop = {
  name: "shop",
  services: [service("web"), service("api", "running", "healthy"), service("db", "exited")],
  previews: [{ service: "web", url: "https://shop.example.com", port: 3000 }],
  error: null,
};
const guest = (email: string, protos: string[], expiresAt: string | null): Guest => ({ email, protos, expiresAt });

describe("tabs of a Proto", () => {
  it("come in the order of the mockup, Charts a tab before Configurations", () => {
    expect(PROTO_TABS.map((tab) => tab.id)).toEqual([
      "overview",
      "services",
      "previews",
      "pulsars",
      "volumes",
      "sharing",
      "variables",
      "charts",
      "configurations",
    ]);
  });

  it("keep the logs of a service in Services, a Pulsar in Pulsars, Skills, Claude and MCP in Configurations", () => {
    expect(tabOf("proto")).toBe("overview");
    expect(tabOf("logs")).toBe("services");
    expect(tabOf("pulsar")).toBe("pulsars");
    expect(tabOf("proto-charts")).toBe("charts");
    expect(tabOf("proto-configurations-mcp")).toBe("configurations");
    expect(tabOf("chart")).toBeNull();
    expect(tabOf(undefined)).toBeNull();
  });
});

describe("counts beside the tabs", () => {
  it("count what each tab lists, of this Proto alone, and none for Overview and Configurations", () => {
    const counts = protoTabCounts({
      proto: shop,
      pulsars: [{ proto: "shop" }, { proto: "shop" }, { proto: "blog" }],
      guests: [
        guest("alice@example.com", ["shop"], null),
        guest("bob@example.com", ["shop", "blog"], "2026-10-30T00:00:00Z"),
        guest("carol@example.com", ["shop"], "2026-10-20T00:00:00Z"),
        guest("dan@example.com", ["blog"], null),
      ],
      variables: 6,
      volumes: [{ proto: "shop" }, { proto: "shop" }, { proto: "blog" }, { proto: null }],
      charts: 3,
      now: NOW,
    });
    expect(counts).toEqual({
      overview: null,
      services: 3,
      previews: 1,
      pulsars: 2,
      volumes: 2,
      sharing: 2,
      variables: 6,
      charts: 3,
      configurations: null,
    });
  });

  it("leave a count unknown while its list is not read, and the services of an unreadable compose file", () => {
    const counts = protoTabCounts({
      proto: { ...shop, error: "yaml: line 3" },
      pulsars: null,
      guests: null,
      variables: null,
      volumes: null,
      charts: null,
      now: NOW,
    });
    expect(counts.services).toBeNull();
    expect(counts.previews).toBe(1);
    expect([counts.pulsars, counts.sharing, counts.variables, counts.volumes, counts.charts]).toEqual([null, null, null, null, null]);
  });

  it("count zero for an empty list, not unknown", () => {
    const counts = protoTabCounts({ proto: { ...shop, services: [], previews: [] }, pulsars: [], guests: [], variables: 0, volumes: [], charts: 0, now: NOW });
    expect(counts.services).toBe(0);
    expect(counts.pulsars).toBe(0);
    expect(counts.sharing).toBe(0);
  });

  it("share with the Guests listed on the Proto whose access still runs, the end itself excluded", () => {
    const ending = guest("eve@example.com", ["shop"], new Date(NOW).toISOString());
    expect(sharingGuests([ending, guest("a@example.com", ["shop"], null)], "shop", NOW).map((one) => one.email)).toEqual(["a@example.com"]);
  });
});

describe("header of a Proto", () => {
  it("counts its services running against all of them", () => {
    expect(runningServices(shop)).toEqual({ running: 2, total: 3 });
    expect(runningServices({ services: [] })).toEqual({ running: 0, total: 0 });
  });

  it("tones a service: ok running, warn unhealthy or restarting, bad exited in a Proto that runs, faint when stopped on purpose", () => {
    expect(serviceTone(service("web"), "running")).toBe("ok");
    expect(serviceTone(service("api", "running", "healthy"), "running")).toBe("ok");
    expect(serviceTone(service("api", "running", "unhealthy"), "running")).toBe("warn");
    expect(serviceTone(service("api", "restarting"), "partial")).toBe("warn");
    expect(serviceTone(service("db", "exited"), "partial")).toBe("bad");
    expect(serviceTone(service("db", "dead"), "running")).toBe("bad");
    expect(serviceTone(service("db", "exited"), "stopped")).toBe("faint");
    expect(serviceTone(service("db", "absent"), "stopped")).toBe("faint");
  });
});
