"use client";

import type { DateField, Filters, FilterOptions, ProjectKind, StatusGroup } from "@/lib/api";
import { DEFAULT_FILTERS } from "@/lib/api";
import { STATUS_COLORS, STATUS_LABELS, zoneGroupFor } from "@/lib/colors";

interface Props {
  filters: Filters;
  options: FilterOptions | null;
  onChange: (f: Filters) => void;
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="space-y-1.5">
      <legend className="mb-1 text-[11px] font-semibold tracking-wide text-gray-500 uppercase">{title}</legend>
      {children}
    </fieldset>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: () => void; children: React.ReactNode }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" className="accent-gray-800" checked={checked} onChange={onChange} />
      {children}
    </label>
  );
}

const DATE_FIELD_LABELS: Record<DateField, string> = {
  approval_create_date: "Approval created",
  approval_issue_date: "Approval issued",
  project_create_date: "Project created",
};

export default function FilterPanel({ filters: f, options, onChange }: Props) {
  const set = (patch: Partial<Filters>) => onChange({ ...f, ...patch });
  const families = options?.zone_family ?? [];

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Filters</h2>
        <button
          type="button"
          className="text-xs text-gray-500 underline hover:text-gray-800"
          onClick={() => onChange(DEFAULT_FILTERS)}
        >
          Reset
        </button>
      </div>

      <Section title="Project">
        <Check checked={f.is_adu === true} onChange={() => set({ is_adu: f.is_adu === true ? null : true })}>
          ADUs only
        </Check>
        <Check
          checked={f.detached === true}
          onChange={() => set({ detached: f.detached === true ? null : true })}
        >
          Scope mentions “detached”
        </Check>
        <select
          aria-label="Approval type"
          className="w-full rounded border border-gray-300 bg-white px-2 py-1 text-sm"
          value={f.approval_type[0] ?? ""}
          onChange={(e) => set({ approval_type: e.target.value ? [e.target.value] : [] })}
        >
          <option value="">All approval types</option>
          {f.approval_type.length > 0 && !options?.approval_type.includes(f.approval_type[0]) && (
            <option value={f.approval_type[0]}>{f.approval_type[0]}</option>
          )}
          {options?.approval_type.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </Section>

      <Section title="Status">
        {(Object.keys(STATUS_LABELS) as StatusGroup[]).map((s) => (
          <Check
            key={s}
            checked={f.status_group.includes(s)}
            onChange={() => set({ status_group: toggle(f.status_group, s) })}
          >
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: STATUS_COLORS[s] }} />
            {STATUS_LABELS[s]}
          </Check>
        ))}
      </Section>

      <Section title="Processing">
        {(options?.processing_code ?? ["Standard", "Express", "Expedite"]).map((p) => (
          <Check
            key={p}
            checked={f.processing_code.includes(p)}
            onChange={() => set({ processing_code: toggle(f.processing_code, p) })}
          >
            {p}
          </Check>
        ))}
        {(["ministerial", "discretionary"] as ProjectKind[]).map((k) => (
          <Check
            key={k}
            checked={f.project_kind.includes(k)}
            onChange={() => set({ project_kind: toggle(f.project_kind, k) })}
          >
            <span className="capitalize">{k}</span>
          </Check>
        ))}
      </Section>

      <Section title="Dates">
        <select
          aria-label="Date field"
          className="w-full rounded border border-gray-300 bg-white px-2 py-1 text-sm"
          value={f.date_field}
          onChange={(e) => set({ date_field: e.target.value as DateField })}
        >
          {(Object.keys(DATE_FIELD_LABELS) as DateField[]).map((d) => (
            <option key={d} value={d}>
              {DATE_FIELD_LABELS[d]}
            </option>
          ))}
        </select>
        <div className="grid grid-cols-2 gap-2">
          <input
            type="date"
            aria-label="From"
            className="rounded border border-gray-300 px-1.5 py-1 text-xs"
            value={f.date_from ?? ""}
            onChange={(e) => set({ date_from: e.target.value || null })}
          />
          <input
            type="date"
            aria-label="To"
            className="rounded border border-gray-300 px-1.5 py-1 text-xs"
            value={f.date_to ?? ""}
            onChange={(e) => set({ date_to: e.target.value || null })}
          />
        </div>
        <Check checked={f.include_pre_2024} onChange={() => set({ include_pre_2024: !f.include_pre_2024 })}>
          Include approvals created before 2024
        </Check>
      </Section>

      <Section title={`Neighborhood${f.neighborhood.length ? ` (${f.neighborhood.length})` : ""}`}>
        <select
          aria-label="Add neighborhood"
          className="w-full rounded border border-gray-300 px-1.5 py-1 text-xs"
          value=""
          onChange={(e) => e.target.value && set({ neighborhood: [...f.neighborhood, e.target.value] })}
        >
          <option value="">{f.neighborhood.length ? "Add another neighborhood…" : "All neighborhoods"}</option>
          {(options?.neighborhood ?? [])
            .filter((n) => !f.neighborhood.includes(n))
            .map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
        </select>
        {f.neighborhood.length + f.community.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {[
              ...f.neighborhood.map((n) => ({ key: "neighborhood" as const, v: n, label: n })),
              ...f.community.map((n) => ({ key: "community" as const, v: n, label: `${n} (community)` })),
            ].map(({ key, v, label }) => (
              <button
                key={`${key}:${v}`}
                type="button"
                onClick={() => set({ [key]: f[key].filter((x) => x !== v) })}
                className="rounded border border-gray-800 bg-gray-800 px-1.5 py-0.5 text-xs text-white"
                aria-label={`Remove ${label}`}
              >
                {label} ×
              </button>
            ))}
          </div>
        )}
      </Section>

      <Section title={`Zone family${f.zone_family.length ? ` (${f.zone_family.length})` : ""}`}>
        <div className="flex max-h-40 flex-wrap gap-1 overflow-y-auto">
          {families.map((fam) => {
            const on = f.zone_family.includes(fam);
            return (
              <button
                key={fam}
                type="button"
                aria-pressed={on}
                onClick={() => set({ zone_family: toggle(f.zone_family, fam) })}
                title={zoneGroupFor(fam).label}
                className={`flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs ${
                  on ? "border-gray-800 bg-gray-800 text-white" : "border-gray-300 bg-white hover:border-gray-500"
                }`}
              >
                <span className="inline-block h-2 w-2 rounded-sm" style={{ backgroundColor: zoneGroupFor(fam).color }} />
                {fam}
              </button>
            );
          })}
        </div>
        {f.zone_code.length > 0 && (
          <div className="text-xs text-gray-600">
            Zone codes: {f.zone_code.join(", ")}{" "}
            <button type="button" className="underline" onClick={() => set({ zone_code: [] })}>
              clear
            </button>
          </div>
        )}
      </Section>
    </div>
  );
}
