import { createPinia, setActivePinia } from "pinia";
import { nextTick, ref } from "vue";
import { beforeEach, describe, expect, it } from "vitest";
import { SECTION_ROUTES, sectionOf } from "../src/lib/sections.ts";
import { useNavCountsStore } from "../src/stores/nav-counts.ts";

// The frame of Equinox (#198): the section each route marks as the current page in the sidebar, the tab
// bar and the shared menu; and the counts of the sections, each from its source, live.

describe("the section of a route", () => {
  it("is the section itself", () => {
    for (const section of SECTION_ROUTES) expect(sectionOf(section)).toBe(section);
  });

  it("is Protos for every page of a Proto, full screen ones included", () => {
    for (const name of ["proto", "proto-services", "logs", "proto-pulsars", "pulsar", "proto-charts", "proto-configurations-mcp", "code-server", "chart"]) {
      expect(sectionOf(name)).toBe("protos");
    }
  });

  it("is the section a child route is named after", () => {
    expect(sectionOf("configurations-skills")).toBe("configurations");
    expect(sectionOf("repositories-review")).toBe("repositories");
  });

  it("is the page Account for it, and nothing out of the frame", () => {
    expect(sectionOf("account")).toBe("account");
    expect(sectionOf("account-github-return")).toBe("account");
    expect(sectionOf("login")).toBeNull();
    expect(sectionOf(undefined)).toBeNull();
    expect(sectionOf(Symbol("route"))).toBeNull();
  });
});

describe("the counts of the sections", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("follows its source, and hides an unknown count or 0", async () => {
    const counts = useNavCountsStore();
    const protos = ref<number | null>(null);
    counts.provide("protos", () => (protos.value === null ? null : { value: protos.value }));
    expect(counts.counts.protos).toBeUndefined();
    protos.value = 0;
    await nextTick();
    expect(counts.counts.protos).toBeUndefined();
    protos.value = 6;
    await nextTick();
    expect(counts.counts.protos).toEqual({ value: 6, tone: "neutral" });
  });

  it("is an alert, a badge on the phone, only when warn or bad", () => {
    const counts = useNavCountsStore();
    counts.provide("guests", () => ({ value: 2 }));
    counts.provide("activity", () => ({ value: 4, tone: "warn", label: "4 things need you" }));
    expect(counts.alerts(counts.counts.guests)).toBe(false);
    expect(counts.alerts(counts.counts.activity)).toBe(true);
    expect(counts.counts.activity?.label).toBe("4 things need you");
    expect(counts.alerts(undefined)).toBe(false);
  });

  it("goes with its source when removed, never with a newer source of the same section", () => {
    const counts = useNavCountsStore();
    const removeOld = counts.provide("protos", () => ({ value: 1 }));
    const removeNew = counts.provide("protos", () => ({ value: 2 }));
    removeOld();
    expect(counts.counts.protos?.value).toBe(2);
    removeNew();
    expect(counts.counts.protos).toBeUndefined();
  });
});
