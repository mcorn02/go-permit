"use client";

// Imports maplibre-gl, which touches `window` at import time, so this module
// must be loaded with next/dynamic({ ssr: false }).
import "maplibre-gl/dist/maplibre-gl.css";

import * as maplibregl from "maplibre-gl";
import type { GeoJSONSource, MapLayerMouseEvent } from "maplibre-gl";
import { type ReactNode, useEffect, useRef } from "react";
import { createRoot, type Root } from "react-dom/client";

import {
  ApiError,
  type BBox,
  type Filters,
  getJSON,
  type PermitCollection,
  type PermitDetail,
  toQuery,
  type ZoneAt,
} from "@/lib/api";
import { STATUS_COLORS, zoneColorExpression } from "@/lib/colors";

import { PermitPopup, PopupMessage, ZonePopup } from "./Popups";

const BASEMAP = "https://tiles.openfreemap.org/styles/positron"; // free, no token
const CITY_BBOX: BBox = [-117.32, 32.53, -116.9, 33.12];
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

// Worker copied into public/ by scripts/copy-maplibre-worker.mjs (postinstall).
maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");

export interface PermitsMeta {
  shown: number;
  total: number;
  truncated: boolean;
  loading: boolean;
  error: string | null;
}

export interface MapFocus {
  bbox: BBox;
  point: [number, number] | null; // geocoded address, gets a marker
  key: number; // changes on every chat answer so the same place re-focuses
}

interface Props {
  filters: Filters;
  focus: MapFocus | null;
  showZoning: boolean;
  onPermitsMeta: (m: PermitsMeta) => void;
  onBoundsChange: (bbox: BBox) => void;
}

function boundsOf(map: maplibregl.Map): BBox {
  const b = map.getBounds();
  return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
}

function errorText(e: unknown): string {
  if (e instanceof ApiError) return `API error ${e.status}: ${e.message}`;
  return "Could not reach the API. Is it running (make api)?";
}

export default function MapView({ filters, focus, showZoning, onPermitsMeta, onBoundsChange }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const readyRef = useRef(false);
  const filtersRef = useRef(filters);
  const callbacksRef = useRef({ onPermitsMeta, onBoundsChange });
  const permitsAbort = useRef<AbortController | null>(null);
  const zoningLoaded = useRef(false);
  const popupRef = useRef<{ popup: maplibregl.Popup; root: Root } | null>(null);

  useEffect(() => {
    callbacksRef.current = { onPermitsMeta, onBoundsChange };
  }, [onPermitsMeta, onBoundsChange]);

  // ---- data loading -------------------------------------------------------

  const loadPermits = useRef(async () => {
    const map = mapRef.current;
    if (!map || !readyRef.current) return;
    permitsAbort.current?.abort();
    const ctrl = new AbortController();
    permitsAbort.current = ctrl;
    const bbox = boundsOf(map);
    callbacksRef.current.onBoundsChange(bbox);
    callbacksRef.current.onPermitsMeta({ shown: 0, total: 0, truncated: false, loading: true, error: null });
    try {
      const fc = await getJSON<PermitCollection>("/permits", toQuery(filtersRef.current, bbox), ctrl.signal);
      (map.getSource("permits") as GeoJSONSource).setData(fc);
      callbacksRef.current.onPermitsMeta({
        shown: fc.features.length,
        total: fc.total,
        truncated: fc.truncated,
        loading: false,
        error: null,
      });
    } catch (e) {
      if (ctrl.signal.aborted) return;
      callbacksRef.current.onPermitsMeta({ shown: 0, total: 0, truncated: false, loading: false, error: errorText(e) });
    }
  });

  const showPopup = useRef((lngLat: maplibregl.LngLatLike, content: ReactNode) => {
    const map = mapRef.current;
    if (!map) return;
    popupRef.current?.popup.remove();
    const el = document.createElement("div");
    const root = createRoot(el);
    root.render(content);
    const popup = new maplibregl.Popup({ maxWidth: "320px" }).setLngLat(lngLat).setDOMContent(el).addTo(map);
    popup.on("close", () => setTimeout(() => root.unmount()));
    popupRef.current = { popup, root };
    return root;
  });

  // ---- map setup (once) ---------------------------------------------------

  useEffect(() => {
    if (!containerRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: BASEMAP,
      center: [-117.15, 32.78],
      zoom: 10.5,
      attributionControl: { compact: true },
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    let moveTimer: ReturnType<typeof setTimeout> | undefined;

    map.on("load", () => {
      map.addSource("zoning", { type: "geojson", data: EMPTY });
      map.addLayer({
        id: "zoning-fill",
        type: "fill",
        source: "zoning",
        layout: { visibility: "none" },
        paint: {
          "fill-color": zoneColorExpression() as maplibregl.ExpressionSpecification,
          "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11, 0.4, 16, 0.2],
        },
      });
      map.addLayer({
        id: "zoning-line",
        type: "line",
        source: "zoning",
        layout: { visibility: "none" },
        paint: { "line-color": "#555", "line-width": 0.4, "line-opacity": 0.6 },
      });

      map.addSource("permits", {
        type: "geojson",
        data: EMPTY,
        cluster: true,
        clusterRadius: 40,
        clusterMaxZoom: 15,
        clusterProperties: {
          issued: ["+", ["case", ["==", ["get", "status_group"], "issued"], 1, 0]],
          in_progress: ["+", ["case", ["==", ["get", "status_group"], "in_progress"], 1, 0]],
          stalled: ["+", ["case", ["==", ["get", "status_group"], "stalled_or_expired"], 1, 0]],
        },
      });
      // Clusters take the color of their most common status.
      map.addLayer({
        id: "clusters",
        type: "circle",
        source: "permits",
        filter: ["has", "point_count"],
        paint: {
          "circle-color": [
            "case",
            [
              "all",
              [">=", ["get", "stalled"], ["get", "issued"]],
              [">=", ["get", "stalled"], ["get", "in_progress"]],
            ],
            STATUS_COLORS.stalled_or_expired,
            [">=", ["get", "in_progress"], ["get", "issued"]],
            STATUS_COLORS.in_progress,
            STATUS_COLORS.issued,
          ],
          "circle-opacity": 0.8,
          "circle-stroke-color": "#fff",
          "circle-stroke-width": 1.5,
          "circle-radius": ["step", ["get", "point_count"], 12, 25, 16, 100, 21, 500, 27],
        },
      });
      map.addLayer({
        id: "cluster-count",
        type: "symbol",
        source: "permits",
        filter: ["has", "point_count"],
        layout: {
          "text-field": ["get", "point_count_abbreviated"],
          "text-font": ["Noto Sans Bold"],
          "text-size": 11,
        },
        paint: { "text-color": "#fff" },
      });
      map.addLayer({
        id: "permit-points",
        type: "circle",
        source: "permits",
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": [
            "match",
            ["get", "status_group"],
            "issued",
            STATUS_COLORS.issued,
            "in_progress",
            STATUS_COLORS.in_progress,
            STATUS_COLORS.stalled_or_expired,
          ],
          "circle-radius": ["case", ["get", "is_adu"], 6, 4.5],
          "circle-stroke-color": ["case", ["get", "is_adu"], "#111", "#fff"],
          "circle-stroke-width": 1.2,
        },
      });

      readyRef.current = true;
      loadPermits.current();
    });

    map.on("moveend", () => {
      clearTimeout(moveTimer);
      moveTimer = setTimeout(() => loadPermits.current(), 250);
    });

    // ---- interactions ----
    for (const layer of ["clusters", "permit-points", "zoning-fill"]) {
      map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
    }

    map.on("click", async (e: MapLayerMouseEvent) => {
      const hit = map.queryRenderedFeatures(e.point, { layers: ["clusters", "permit-points"] })[0];
      if (hit?.layer.id === "clusters") {
        const zoom = await (map.getSource("permits") as GeoJSONSource).getClusterExpansionZoom(
          hit.properties.cluster_id as number,
        );
        map.easeTo({ center: (hit.geometry as GeoJSON.Point).coordinates as [number, number], zoom });
        return;
      }
      if (hit?.layer.id === "permit-points") {
        const id = hit.properties.approval_id as string;
        const coords = (hit.geometry as GeoJSON.Point).coordinates as [number, number];
        const root = showPopup.current(coords, <PopupMessage text="Loading…" />);
        try {
          const p = await getJSON<PermitDetail>(`/permits/${encodeURIComponent(id)}`);
          root?.render(<PermitPopup p={p} />);
        } catch (err) {
          root?.render(<PopupMessage text={errorText(err)} />);
        }
        return;
      }
      if (map.getLayoutProperty("zoning-fill", "visibility") === "visible") {
        const root = showPopup.current(e.lngLat, <PopupMessage text="Loading zone…" />);
        try {
          const params = new URLSearchParams({ lat: String(e.lngLat.lat), lng: String(e.lngLat.lng) });
          const z = await getJSON<ZoneAt>("/zone-at", params);
          root?.render(<ZonePopup z={z} />);
        } catch (err) {
          const msg = err instanceof ApiError && err.status === 404 ? "No City zoning here." : errorText(err);
          root?.render(<PopupMessage text={msg} />);
        }
      }
    });

    return () => {
      clearTimeout(moveTimer);
      permitsAbort.current?.abort();
      readyRef.current = false;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // ---- react to props -----------------------------------------------------

  useEffect(() => {
    filtersRef.current = filters;
    loadPermits.current();
  }, [filters]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const apply = async () => {
      const vis = showZoning ? "visible" : "none";
      map.setLayoutProperty("zoning-fill", "visibility", vis);
      map.setLayoutProperty("zoning-line", "visibility", vis);
      if (showZoning && !zoningLoaded.current) {
        zoningLoaded.current = true; // whole city once (~3 MB), then cached in the source
        try {
          const fc = await getJSON<GeoJSON.FeatureCollection>("/zoning", toQuery({}, CITY_BBOX));
          (map.getSource("zoning") as GeoJSONSource).setData(fc);
        } catch {
          zoningLoaded.current = false;
        }
      }
    };
    if (readyRef.current) apply();
    else map.once("load", apply);
  }, [showZoning]);

  const markerRef = useRef<maplibregl.Marker | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focus) return;
    const [a, b, c, d] = focus.bbox;
    map.fitBounds(
      [
        [a, b],
        [c, d],
      ],
      { padding: 60, maxZoom: 16, duration: 800 },
    );
    markerRef.current?.remove();
    markerRef.current = focus.point ? new maplibregl.Marker({ color: "#111" }).setLngLat(focus.point).addTo(map) : null;
  }, [focus]);

  return <div ref={containerRef} className="h-full w-full" />;
}
