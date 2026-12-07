import { describe, expect, it } from "vitest";

import { activeFilters, DEFAULT_FILTERS, specToFilters } from "./api";
import { chipsFor } from "./chips";

describe("chips", () => {
  it("has no chips for default filters", () => {
    expect(chipsFor(DEFAULT_FILTERS)).toEqual([]);
  });

  it("makes one removable chip per value", () => {
    const f = { ...DEFAULT_FILTERS, is_adu: true, zone_family: ["RS", "RM"], date_from: "2025-01-01" };
    const chips = chipsFor(f);
    expect(chips.map((c) => c.label)).toEqual(["ADUs", "Zone RS", "Zone RM", "Created 2025-01-01 to now"]);
    expect(chips.find((c) => c.id === "zone_family:RS")!.remove(f).zone_family).toEqual(["RM"]);
    expect(chips.find((c) => c.id === "dates")!.remove(f).date_from).toBeNull();
    expect(chips.find((c) => c.id === "is_adu")!.remove(f).is_adu).toBeNull();
  });

  it("labels place chips by name", () => {
    const f = { ...DEFAULT_FILTERS, neighborhood: ["North Park"], community: ["Clairemont Mesa"] };
    expect(chipsFor(f).map((c) => c.label)).toEqual(["North Park", "Clairemont Mesa (community)"]);
    expect(chipsFor(f)[0].remove(f).neighborhood).toEqual([]);
  });
});

describe("chat spec <-> filters", () => {
  it("maps a spec onto defaults and drops chat-only fields", () => {
    const f = specToFilters({
      intent: "compare",
      place: "North Park",
      group_by: "zone_family",
      is_adu: true,
      status_group: ["issued"],
      date_from: null,
    });
    expect(f).toEqual({ ...DEFAULT_FILTERS, is_adu: true, status_group: ["issued"] });
    expect("intent" in f).toBe(false);
  });

  it("sends only non-default filters back to the chat", () => {
    expect(activeFilters({ ...DEFAULT_FILTERS, is_adu: true })).toEqual({ is_adu: true });
  });
});
