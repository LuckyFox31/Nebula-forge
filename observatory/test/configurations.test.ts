import { describe, expect, it } from "vitest";
import { NURSERY } from "../shared/activity.ts";
import type { McpServer } from "../shared/mcp.ts";
import type { InstalledPlugin } from "../shared/plugins.ts";
import type { Nursery, Proto } from "../shared/protos.ts";
import type { InstalledSkill } from "../shared/skills.ts";
import { newerSources, restartSessions, tokenState, updatablePlugins } from "../src/lib/configurations.ts";

// What the page Configurations and the Configurations tab of a Proto compute (#207): the sessions to restart, the
// sources of Skills with a newer commit, the tokens of an MCP server, the plugins an update would change.

const proto = (name: string, restartNeeded: boolean) => ({ name, restartNeeded }) as Proto;
const nursery = (restartNeeded: boolean) => ({ session: "active", restartNeeded }) as Nursery;

describe("sessions to restart", () => {
  it("list the Nursery first, then the Protos by name, only those that started before the change", () => {
    const protos = [proto("shop", true), proto("blog", false), proto("first-light", true)];
    expect(restartSessions(protos, nursery(true))).toEqual([
      { name: NURSERY, nursery: true },
      { name: "first-light", nursery: false },
      { name: "shop", nursery: false },
    ]);
    expect(restartSessions(protos, nursery(false)).map((session) => session.name)).toEqual(["first-light", "shop"]);
    expect(restartSessions([], null)).toEqual([]);
  });

  it("of a Proto, give its session alone, never the Nursery", () => {
    const protos = [proto("shop", true), proto("blog", true)];
    expect(restartSessions(protos, nursery(true), "shop")).toEqual([{ name: "shop", nursery: false }]);
    expect(restartSessions([proto("shop", false)], nursery(true), "shop")).toEqual([]);
  });
});

const skill = (name: string, source: string | null, commit: string | null, latest: string | null) =>
  ({ name, source, commit, latest, status: "tracked" }) as InstalledSkill;

describe("sources with a newer commit", () => {
  it("count the Skills an update of each source would change, in the order of the list", () => {
    const skills = [
      skill("tdd", "mattpocock/skills", "3e9a1c0", "f00ba12"),
      skill("house-style", "nebula-protos/house-skills", "9b2d4e1", "9b2d4e1"),
      skill("grilling", "mattpocock/skills", "3e9a1c0", "f00ba12"),
      skill("lint", "acme/skills", "1111111", "2222222"),
      skill("scratch", null, null, null),
      skill("unchecked", "acme/other", "3333333", null),
    ];
    expect(newerSources(skills)).toEqual([
      { source: "mattpocock/skills", latest: "f00ba12", count: 2 },
      { source: "acme/skills", latest: "2222222", count: 1 },
    ]);
    expect(newerSources([])).toEqual([]);
  });
});

const server = (variables: McpServer["variables"], missing = false): McpServer => ({ name: "linear", config: {}, variables, missing });

describe("tokens of an MCP server", () => {
  it("tell whether one is missing, how many are set, or that it has none", () => {
    expect(tokenState(server([{ name: "NEBULA_MCP_LINEAR", token: true, present: true }]))).toEqual({ kind: "set", count: 1 });
    expect(tokenState(server([{ name: "HOME", token: false, present: true }]))).toEqual({ kind: "none" });
    const missing = server(
      [
        { name: "NEBULA_MCP_A", token: true, present: false },
        { name: "NEBULA_MCP_B", token: true, present: true },
      ],
      true,
    );
    expect(tokenState(missing)).toEqual({ kind: "missing", count: 1 });
  });
});

const plugin = (id: string, version: string | null, available_version: string | null) => ({ id, version, available_version }) as InstalledPlugin;

describe("plugins an update would change", () => {
  it("are those whose marketplace offers another version than installed", () => {
    const plugins = [plugin("a@m", "1.3.0", "1.3.1"), plugin("b@m", "1.0.0", "1.0.0"), plugin("c@m", "1.0.0", null), plugin("d@m", null, "2.0.0")];
    expect(updatablePlugins(plugins).map((entry) => entry.id)).toEqual(["a@m", "d@m"]);
  });
});
