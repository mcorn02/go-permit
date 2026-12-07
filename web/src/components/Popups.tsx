"use client";

import type { Metrics, PermitDetail, ZoneAt } from "@/lib/api";
import { STATUS_COLORS, STATUS_LABELS, zoneGroupFor } from "@/lib/colors";
import { fmtDate, fmtDays, fmtInt, fmtMoney, fmtPct } from "@/lib/format";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-gray-500">{label}</span>
      <span className="text-right">{children}</span>
    </div>
  );
}

export function PermitPopup({ p }: { p: PermitDetail }) {
  const scope = p.approval_scope ?? p.project_scope;
  return (
    <div className="w-72 space-y-2 text-xs text-gray-900">
      <div>
        <div className="font-semibold">{p.approval_type}</div>
        <div className="text-gray-500">
          {p.approval_id} · {p.project_id}
        </div>
        {p.address && <div className="text-gray-700">{p.address}</div>}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        <span
          className="rounded px-1.5 py-0.5 font-medium text-white"
          style={{ backgroundColor: STATUS_COLORS[p.status_group] }}
        >
          {STATUS_LABELS[p.status_group]}
        </span>
        <span className="rounded bg-gray-100 px-1.5 py-0.5">{p.approval_status}</span>
        {p.is_adu && <span className="rounded bg-amber-100 px-1.5 py-0.5">ADU ({p.adu_confidence})</span>}
      </div>
      {scope && <p className="max-h-24 overflow-y-auto leading-snug text-gray-700">{scope}</p>}
      <div className="space-y-0.5">
        <Row label="Project created">{fmtDate(p.project_create_date)}</Row>
        <Row label="Approval created">{fmtDate(p.approval_create_date)}</Row>
        <Row label="Issued">{fmtDate(p.approval_issue_date)}</Row>
        <Row label="Days to issue">{fmtDays(p.days_to_issue)}</Row>
        {p.approval_expire_date && <Row label="Expires">{fmtDate(p.approval_expire_date)}</Row>}
        <Row label="Valuation">{fmtMoney(p.valuation)}</Row>
        {(p.adu_total ?? 0) + (p.jadu_total ?? 0) > 0 && (
          <Row label="ADU / JADU units">
            {fmtInt(p.adu_total ?? 0)} / {fmtInt(p.jadu_total ?? 0)}
          </Row>
        )}
        <Row label="Neighborhood">
          {p.neighborhood ?? "—"}
          {p.community && p.community !== p.neighborhood && <span className="text-gray-500"> ({p.community})</span>}
        </Row>
        <Row label="Zone">
          {p.zone_code ?? "—"}
          {p.zone_join_method === "nearest" && <span className="text-gray-500"> (nearest)</span>}
        </Row>
        <Row label="Process">
          {p.project_kind}
          {p.processing_code ? ` · ${p.processing_code}` : ""}
        </Row>
      </div>
    </div>
  );
}

function MetricsLine({ label, m }: { label: string; m: Metrics }) {
  return (
    <div>
      <div className="font-medium">
        {label}: {fmtInt(m.n)} projects
      </div>
      <div className="text-gray-600">
        {m.median_days_to_issue === null ? "none issued yet" : `median ${fmtDays(m.median_days_to_issue)} to issue`} ·{" "}
        {fmtPct(m.pct_issued)} issued ·{" "}
        {fmtPct(m.pct_stalled)} stalled
      </div>
    </div>
  );
}

export function ZonePopup({ z }: { z: ZoneAt }) {
  const group = zoneGroupFor(z.zone_family);
  return (
    <div className="w-64 space-y-2 text-xs text-gray-900">
      <div>
        <div className="flex items-center gap-2 font-semibold">
          <span className="inline-block h-3 w-3 rounded-sm" style={{ backgroundColor: group.color }} />
          {z.zone_code}
        </div>
        <div className="text-gray-500">
          {z.zone_label ?? group.label}
          {z.match === "nearest" ? " · nearest zone" : ""}
        </div>
        {z.neighborhood && (
          <div className="text-gray-700">
            {z.neighborhood}
            {z.community && z.community !== z.neighborhood ? `, ${z.community} community` : ""}
          </div>
        )}
      </div>
      <MetricsLine label="All permits" m={z.stats.projects} />
      <MetricsLine label="ADUs" m={z.adu_stats.projects} />
      {z.adu_stats.small_sample && (
        <div className="text-amber-700">
          Small ADU sample (&lt; {z.adu_stats.small_sample_threshold} projects)
        </div>
      )}
      <div className="text-gray-400">Approvals created 2024+, counted per project</div>
    </div>
  );
}

export function PopupMessage({ text }: { text: string }) {
  return <div className="text-xs text-gray-700">{text}</div>;
}
