// Typed client for the FastAPI backend (api/main.py). Filter fields mirror
// api/filters.py PermitFilters; keep them in sync.

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type StatusGroup = "issued" | "in_progress" | "stalled_or_expired";
export type ProjectKind = "ministerial" | "discretionary";
export type DateField = "approval_create_date" | "approval_issue_date" | "project_create_date";

export interface Filters {
  approval_type: string[];
  is_adu: boolean | null;
  detached: boolean | null;
  project_kind: ProjectKind[];
  processing_code: string[];
  status_group: StatusGroup[];
  zone_code: string[];
  zone_family: string[];
  date_field: DateField;
  date_from: string | null; // YYYY-MM-DD
  date_to: string | null;
  valuation_min: number | null;
  valuation_max: number | null;
  include_pre_2024: boolean;
}

export const DEFAULT_FILTERS: Filters = {
  approval_type: [],
  is_adu: null,
  detached: null,
  project_kind: [],
  processing_code: [],
  status_group: [],
  zone_code: [],
  zone_family: [],
  date_field: "approval_create_date",
  date_from: null,
  date_to: null,
  valuation_min: null,
  valuation_max: null,
  include_pre_2024: false,
};

export type BBox = [number, number, number, number]; // minLng, minLat, maxLng, maxLat

/** Build query params: arrays repeat the key, null/empty values are omitted,
 *  and values equal to the API default are left out to keep URLs short. */
export function toQuery(filters: Partial<Filters>, bbox?: BBox | null): URLSearchParams {
  const q = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value === null || value === undefined || value === "") continue;
    if (Array.isArray(value)) {
      for (const v of value) q.append(key, String(v));
    } else if (key === "date_field" && value === DEFAULT_FILTERS.date_field) {
      continue;
    } else if (key === "include_pre_2024" && value === false) {
      continue;
    } else {
      q.set(key, String(value));
    }
  }
  if (bbox) q.set("bbox", bbox.map((n) => n.toFixed(5)).join(","));
  return q;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function getJSON<T>(path: string, params?: URLSearchParams, signal?: AbortSignal): Promise<T> {
  const url = `${API_URL}${path}${params && params.size ? `?${params}` : ""}`;
  const res = await fetch(url, { signal });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

// ---- Response types -------------------------------------------------------

export interface Metrics {
  n: number;
  n_with_days: number;
  median_days_to_issue: number | null;
  p75_days_to_issue: number | null;
  pct_issued: number | null;
  pct_stalled: number | null;
}

export interface Stats {
  approvals: Metrics;
  projects: Metrics;
  by_year: { year: number | null; approvals: Metrics; projects: Partial<Metrics> }[];
  small_sample: boolean;
  small_sample_threshold: number;
  data_as_of: string;
}

export interface PermitPointProps {
  approval_id: string;
  project_id: string;
  approval_type: string;
  status_group: StatusGroup;
  is_adu: boolean;
  approval_create_date: string | null;
  approval_issue_date: string | null;
  days_to_issue: number | null;
  zone_code: string | null;
  zone_family: string | null;
}

export interface PermitCollection extends GeoJSON.FeatureCollection<GeoJSON.Point, PermitPointProps> {
  total: number;
  truncated: boolean;
}

export type PermitDetail = PermitPointProps & {
  address: string | null;
  apn: string | null;
  project_title: string | null;
  project_scope: string | null;
  approval_scope: string | null;
  approval_status: string;
  project_kind: ProjectKind;
  processing_code: string | null;
  project_create_date: string | null;
  approval_expire_date: string | null;
  approval_close_date: string | null;
  valuation: number | null;
  floor_area: number | null;
  stories: number | null;
  adu_total: number | null;
  jadu_total: number | null;
  adu_confidence: "high" | "medium" | "low" | null;
  adu_match_reason: string | null;
  zone_join_method: string | null;
  data_as_of: string;
};

export interface ZoneAt {
  zone_code: string;
  zone_family: string;
  match: "contains" | "nearest";
  stats: Stats;
  adu_stats: Stats;
}

export interface FilterOptions {
  approval_type: string[];
  project_kind: ProjectKind[];
  processing_code: string[];
  status_group: StatusGroup[];
  zone_family: string[];
  zone_code: string[];
  date_fields: DateField[];
  date_range: { min: string; max: string };
  data_as_of: string;
}
