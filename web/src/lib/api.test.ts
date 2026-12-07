import { describe, expect, it } from "vitest";

import { DEFAULT_FILTERS, toQuery } from "./api";
import { zoneColorExpression, zoneGroupFor } from "./colors";
import { fmtDate, fmtDays, fmtPct } from "./format";

describe("toQuery", () => {
  it("omits defaults and empty values", () => {
    expect(toQuery(DEFAULT_FILTERS).toString()).toBe("");
  });

  it("repeats array keys and serializes booleans, dates and bbox", () => {
    const q = toQuery(
      {
        ...DEFAULT_FILTERS,
        is_adu: true,
        status_group: ["issued", "in_progress"],
        zone_family: ["RS"],
        date_field: "approval_issue_date",
        date_from: "2025-01-01",
        include_pre_2024: true,
      },
      [-117.2, 32.7, -117.1, 32.8],
    );
    expect(q.getAll("status_group")).toEqual(["issued", "in_progress"]);
    expect(q.get("is_adu")).toBe("true");
    expect(q.get("zone_family")).toBe("RS");
    expect(q.get("date_field")).toBe("approval_issue_date");
    expect(q.get("date_from")).toBe("2025-01-01");
    expect(q.get("include_pre_2024")).toBe("true");
    expect(q.get("bbox")).toBe("-117.20000,32.70000,-117.10000,32.80000");
    expect(q.has("date_to")).toBe(false);
  });

  it("keeps is_adu=false (distinct from 'any')", () => {
    expect(toQuery({ is_adu: false }).get("is_adu")).toBe("false");
  });
});

describe("format", () => {
  it("formats days, pct, dates", () => {
    expect(fmtDays(208)).toBe("208 days");
    expect(fmtDays(1)).toBe("1 day");
    expect(fmtDays(null)).toBe("—");
    expect(fmtPct(24.7)).toBe("25%");
    expect(fmtDate("2025-06-10")).toBe("Jun 10, 2025");
  });
});

describe("zone colors", () => {
  it("groups families and falls back for planned districts", () => {
    expect(zoneGroupFor("RS").label).toBe("Single-family residential");
    expect(zoneGroupFor("CVPD").label).toBe("Planned district / other");
    const expr = zoneColorExpression();
    expect(expr[0]).toBe("match");
    expect(expr.length % 2).toBe(1); // match, input, (labels, color)*, fallback
  });
});
