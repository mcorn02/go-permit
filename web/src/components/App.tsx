"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useState } from "react";

import {
  type BBox,
  type ChatResponse,
  DEFAULT_FILTERS,
  type FilterOptions,
  type Filters,
  getJSON,
  specToFilters,
} from "@/lib/api";
import { PLANNED_DISTRICT, STATUS_COLORS, STATUS_LABELS, ZONE_GROUPS } from "@/lib/colors";
import { fmtInt } from "@/lib/format";

import ChatBar from "./ChatBar";
import FilterPanel from "./FilterPanel";
import type { MapFocus, PermitsMeta } from "./MapView";
import StatsCard from "./StatsCard";

// maplibre-gl reads `window` on import, so the map renders only in the browser.
const MapView = dynamic(() => import("./MapView"), {
  ssr: false,
  loading: () => <div className="h-full w-full bg-gray-100" />,
});

export default function App() {
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS);
  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [showZoning, setShowZoning] = useState(false);
  const [bbox, setBbox] = useState<BBox | null>(null);
  const [meta, setMeta] = useState<PermitsMeta | null>(null);
  const [focus, setFocus] = useState<MapFocus | null>(null);

  // Chat and filter panel share one filter state, so they always agree.
  const onChatResult = useCallback((res: ChatResponse) => {
    setFilters(specToFilters(res.filter_spec));
    if (res.map_focus) setFocus({ bbox: res.map_focus, point: res.place?.point ?? null, key: Date.now() });
  }, []);

  useEffect(() => {
    getJSON<FilterOptions>("/filters/options")
      .then(setOptions)
      .catch(() => setOptions(null));
  }, []);

  const onBoundsChange = useCallback((b: BBox) => setBbox(b), []);
  const onPermitsMeta = useCallback((m: PermitsMeta) => setMeta(m), []);

  return (
    <div className="flex h-dvh w-full overflow-hidden text-gray-900">
      <aside className="flex w-80 shrink-0 flex-col gap-4 overflow-y-auto border-r border-gray-200 bg-white p-4">
        <header>
          <h1 className="text-base font-semibold">San Diego Permit Map</h1>
          <p className="text-xs text-gray-500">Past City of San Diego approvals, 2024 onward</p>
        </header>
        <StatsCard filters={filters} bbox={bbox} />
        <FilterPanel filters={filters} options={options} onChange={setFilters} />
      </aside>

      <main className="relative flex-1">
        <MapView
          filters={filters}
          focus={focus}
          showZoning={showZoning}
          onPermitsMeta={onPermitsMeta}
          onBoundsChange={onBoundsChange}
        />
        <ChatBar filters={filters} onFilters={setFilters} onResult={onChatResult} />

        {/* Legend + layer toggle */}
        <div className="absolute top-3 left-3 w-56 space-y-2 rounded-lg bg-white/95 p-3 text-xs shadow">
          <div className="space-y-1">
            {Object.entries(STATUS_LABELS).map(([k, label]) => (
              <div key={k} className="flex items-center gap-2">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: STATUS_COLORS[k as keyof typeof STATUS_COLORS] }}
                />
                {label}
              </div>
            ))}
            <div className="flex items-center gap-2 text-gray-500">
              <span className="inline-block h-2.5 w-2.5 rounded-full border border-gray-900" />
              ADU (dark outline)
            </div>
          </div>
          <label className="flex items-center gap-2 border-t border-gray-200 pt-2 font-medium">
            <input type="checkbox" checked={showZoning} onChange={() => setShowZoning(!showZoning)} />
            Zoning layer
          </label>
          {showZoning && (
            <div className="space-y-0.5">
              {[...ZONE_GROUPS, PLANNED_DISTRICT].map((g) => (
                <div key={g.label} className="flex items-center gap-2">
                  <span className="inline-block h-2.5 w-2.5 rounded-sm opacity-70" style={{ backgroundColor: g.color }} />
                  {g.label}
                </div>
              ))}
              <div className="pt-1 text-gray-500">Click an area for zone stats</div>
            </div>
          )}
        </div>

        {/* Load / truncation status */}
        {meta && (meta.loading || meta.truncated || meta.error) && (
          <div
            role="status"
            className={`absolute top-3 left-1/2 -translate-x-1/2 rounded-full px-3 py-1 text-xs shadow ${
              meta.error ? "bg-red-50 text-red-800" : "bg-white/95 text-gray-700"
            }`}
          >
            {meta.error ??
              (meta.loading
                ? "Loading permits…"
                : `Showing ${fmtInt(meta.shown)} of ${fmtInt(meta.total)} permits in view. Zoom in or filter to see all.`)}
          </div>
        )}

        <div className="absolute bottom-2 left-2 max-w-md rounded bg-white/90 px-2 py-1 text-[11px] text-gray-600 shadow-sm">
          Informational only. Based on historical City of San Diego open data, not official permitting guidance.
          Check with Development Services before relying on it.
        </div>
      </main>
    </div>
  );
}
