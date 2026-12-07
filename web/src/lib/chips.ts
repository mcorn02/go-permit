import { DEFAULT_FILTERS, type Filters } from "./api";
import { STATUS_LABELS } from "./colors";

export interface Chip {
  id: string;
  label: string;
  /** Filters with this chip removed. */
  remove: (f: Filters) => Filters;
}

type ListKey =
  | "status_group"
  | "neighborhood"
  | "community"
  | "zone_family"
  | "zone_code"
  | "approval_type"
  | "processing_code"
  | "project_kind";

const DATE_LABEL: Record<Filters["date_field"], string> = {
  approval_create_date: "Created",
  approval_issue_date: "Issued",
  project_create_date: "Project created",
};

function listChips(f: Filters, key: ListKey, label: (v: string) => string): Chip[] {
  return (f[key] as string[]).map((v) => ({
    id: `${key}:${v}`,
    label: label(v),
    remove: (cur: Filters) => ({ ...cur, [key]: (cur[key] as string[]).filter((x) => x !== v) }),
  }));
}

/** One removable chip per active (non-default) filter value. */
export function chipsFor(f: Filters): Chip[] {
  const chips: Chip[] = [];
  if (f.is_adu !== null) {
    chips.push({ id: "is_adu", label: f.is_adu ? "ADUs" : "Not ADUs", remove: (c) => ({ ...c, is_adu: null }) });
  }
  if (f.detached !== null) {
    chips.push({ id: "detached", label: "Mentions detached", remove: (c) => ({ ...c, detached: null }) });
  }
  chips.push(...listChips(f, "status_group", (v) => STATUS_LABELS[v as keyof typeof STATUS_LABELS] ?? v));
  chips.push(...listChips(f, "neighborhood", (v) => v));
  chips.push(...listChips(f, "community", (v) => `${v} (community)`));
  chips.push(...listChips(f, "zone_family", (v) => `Zone ${v}`));
  chips.push(...listChips(f, "zone_code", (v) => v));
  chips.push(...listChips(f, "approval_type", (v) => v));
  chips.push(...listChips(f, "processing_code", (v) => v));
  chips.push(...listChips(f, "project_kind", (v) => v[0].toUpperCase() + v.slice(1)));
  if (f.date_from || f.date_to) {
    chips.push({
      id: "dates",
      label: `${DATE_LABEL[f.date_field]} ${f.date_from ?? "any"} to ${f.date_to ?? "now"}`,
      remove: (c) => ({ ...c, date_from: null, date_to: null, date_field: DEFAULT_FILTERS.date_field }),
    });
  }
  if (f.valuation_min !== null || f.valuation_max !== null) {
    chips.push({
      id: "valuation",
      label: `Valuation $${f.valuation_min ?? 0} to ${f.valuation_max === null ? "any" : `$${f.valuation_max}`}`,
      remove: (c) => ({ ...c, valuation_min: null, valuation_max: null }),
    });
  }
  if (f.include_pre_2024) {
    chips.push({ id: "pre2024", label: "Incl. pre-2024", remove: (c) => ({ ...c, include_pre_2024: false }) });
  }
  return chips;
}
