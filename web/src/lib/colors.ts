import type { StatusGroup } from "./api";

export const STATUS_COLORS: Record<StatusGroup, string> = {
  issued: "#2e7d32",
  in_progress: "#1e88e5",
  stalled_or_expired: "#d84315",
};

export const STATUS_LABELS: Record<StatusGroup, string> = {
  issued: "Issued",
  in_progress: "In progress",
  stalled_or_expired: "Stalled / expired",
};

// Zone families (the code prefix, e.g. RS from RS-1-7) grouped for display.
export interface ZoneGroup {
  label: string;
  color: string;
  families: string[];
}

export const ZONE_GROUPS: ZoneGroup[] = [
  { label: "Single-family residential", color: "#f6d860", families: ["RS", "RX", "RT"] },
  { label: "Multi-family residential", color: "#f0a04b", families: ["RM", "OTRM", "OTRS"] },
  { label: "Commercial", color: "#e05a6d", families: ["CC", "CN", "CO", "CR", "CV", "CP", "OTCC"] },
  { label: "Mixed use", color: "#b56cd1", families: ["EMX", "RMX", "OTMCR", "OTOP"] },
  { label: "Industrial", color: "#7a86b8", families: ["IL", "IH", "IP", "IS", "IBT"] },
  { label: "Open space / agriculture", color: "#7fbf7b", families: ["OP", "OC", "OR", "OF", "AR", "AG"] },
];
export const PLANNED_DISTRICT = { label: "Planned district / other", color: "#9aa5b1" };

export function zoneGroupFor(family: string | null | undefined): { label: string; color: string } {
  if (!family) return PLANNED_DISTRICT;
  return ZONE_GROUPS.find((g) => g.families.includes(family)) ?? PLANNED_DISTRICT;
}

/** MapLibre `match` expression: zone_family -> group color. */
export function zoneColorExpression(): unknown[] {
  const expr: unknown[] = ["match", ["get", "zone_family"]];
  for (const g of ZONE_GROUPS) expr.push(g.families, g.color);
  expr.push(PLANNED_DISTRICT.color);
  return expr;
}
