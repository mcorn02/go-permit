"use client";

import { useEffect, useState } from "react";

import { type BBox, type Filters, getJSON, type Stats, toQuery } from "@/lib/api";
import { fmtDate, fmtDays, fmtInt, fmtPct } from "@/lib/format";

interface Props {
  filters: Filters;
  bbox: BBox | null;
}

function Big({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-lg leading-tight font-semibold">{value}</div>
      <div className="text-[11px] text-gray-500">{label}</div>
    </div>
  );
}

export default function StatsCard({ filters, bbox }: Props) {
  const [inView, setInView] = useState(false);
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const viewBbox = inView ? bbox : null;

  useEffect(() => {
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setLoading(true);
      try {
        setStats(await getJSON<Stats>("/stats", toQuery(filters, viewBbox), ctrl.signal));
        setError(null);
      } catch {
        if (!ctrl.signal.aborted) setError("Stats unavailable");
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    }, 200);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [filters, viewBbox]);

  const p = stats?.projects;
  const a = stats?.approvals;

  return (
    <section className={`space-y-3 rounded-lg border border-gray-200 bg-gray-50 p-3 ${loading ? "opacity-60" : ""}`}>
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Summary</h2>
        <label className="flex items-center gap-1 text-xs text-gray-600">
          <input type="checkbox" checked={inView} onChange={() => setInView(!inView)} />
          Map view only
        </label>
      </div>
      {error && <div className="text-xs text-red-700">{error}</div>}
      {p && a && (
        <>
          <div className="grid grid-cols-2 gap-3">
            <Big label="projects" value={fmtInt(p.n)} />
            <Big label="median days to issue" value={fmtDays(p.median_days_to_issue).replace(" days", "")} />
            <Big label="issued" value={fmtPct(p.pct_issued)} />
            <Big label="stalled / expired" value={fmtPct(p.pct_stalled)} />
          </div>
          <div className="text-xs text-gray-600">
            p75 {fmtDays(p.p75_days_to_issue)} · {fmtInt(a.n)} approvals (median {fmtDays(a.median_days_to_issue)},{" "}
            {fmtPct(a.pct_stalled)} stalled)
          </div>
          {stats.small_sample && (
            <div className="rounded bg-amber-50 px-2 py-1 text-xs text-amber-800">
              Small sample: fewer than {stats.small_sample_threshold} projects. Treat these numbers with caution.
            </div>
          )}
          {stats.by_year.length > 1 && (
            <table className="w-full text-xs">
              <thead className="text-gray-500">
                <tr>
                  <th className="text-left font-normal">Created</th>
                  <th className="text-right font-normal">Projects</th>
                  <th className="text-right font-normal">Median days</th>
                  <th className="text-right font-normal">Stalled</th>
                </tr>
              </thead>
              <tbody>
                {stats.by_year.map((y) => (
                  <tr key={y.year ?? "none"}>
                    <td>{y.year ?? "—"}</td>
                    <td className="text-right">{fmtInt(y.projects.n)}</td>
                    <td className="text-right">{fmtInt(y.projects.median_days_to_issue ?? null)}</td>
                    <td className="text-right">{fmtPct(y.projects.pct_stalled ?? null)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="text-[11px] text-gray-400">
            Counted per project · recent years look faster because slow permits aren’t issued yet · data as of{" "}
            {fmtDate(stats.data_as_of)}
          </div>
        </>
      )}
    </section>
  );
}
