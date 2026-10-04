import { describe, expect, it } from "vitest";
import { changedManaged, withManaged } from "../shared/claude-config.ts";

// The check the interface makes before saving settings, as the CLI makes it (nebula config write), and
// the merge of what Ansible enforces, as the claude role merges it.

const managed = { "permissions.defaultMode": "auto" };

describe("the settings Ansible enforces", () => {
  it("may be left out, or given their value, globally", () => {
    expect(changedManaged({ model: "opus" }, {}, { level: "global", managed })).toEqual([]);
    expect(changedManaged({ permissions: { defaultMode: "auto" } }, {}, { level: "global", managed })).toEqual([]);
    expect(changedManaged({ permissions: { defaultMode: "plan" } }, {}, { level: "global", managed })).toEqual(["permissions.defaultMode"]);
  });

  it("are changed by a step of their path that holds no object", () => {
    expect(changedManaged({ permissions: "all" }, {}, { level: "global", managed })).toEqual(["permissions.defaultMode"]);
  });

  it("are never set by a Proto, unless its file already had them", () => {
    expect(changedManaged({ permissions: { defaultMode: "auto" } }, {}, { level: "proto", managed })).toEqual(["permissions.defaultMode"]);
    const before = { permissions: { defaultMode: "plan" } };
    expect(changedManaged(before, before, { level: "proto", managed })).toEqual([]);
  });

  it("are merged into the settings, keeping the rest", () => {
    expect(withManaged({ permissions: { allow: ["Bash(npm test)"] }, model: "opus" }, managed)).toEqual({
      permissions: { allow: ["Bash(npm test)"], defaultMode: "auto" },
      model: "opus",
    });
    expect(withManaged({ permissions: "all" }, managed)).toEqual({ permissions: { defaultMode: "auto" } });
  });
});
