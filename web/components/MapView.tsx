"use client";
import maplibregl, {type GeoJSONSource, type Map as GLMap, type StyleSpecification} from "maplibre-gl";
import {Minus, Plus, RotateCcw} from "lucide-react";
import {useEffect, useRef, useState} from "react";
import {type Atlas, CHANGE, COLORS, DENSITY, type Filter, type Layer, type Selection, seriesTotal} from "./data";

const background = "#1c2a32";
const empty = {type: "FeatureCollection" as const, features: []};
const ATTRIBUTION = "© <a href=\"https://www.openstreetmap.org/copyright\" target=\"_blank\" rel=\"noreferrer\">OpenStreetMap contributors</a> (ODbL) · Boundaries © <a href=\"https://data.gov.lt/datasets/1346/\" target=\"_blank\" rel=\"noreferrer\">Registrų centras</a> (CC BY 4.0)";

function densityColor(): maplibregl.ExpressionSpecification {
  const steps: (number | string)[] = [];
  for (const d of DENSITY) steps.push(d.min, d.color);
  return ["step", ["coalesce", ["feature-state", "count"], 0], "rgba(0,0,0,0)", ...steps] as maplibregl.ExpressionSpecification;
}
function changeColor(): maplibregl.ExpressionSpecification {
  const v: maplibregl.ExpressionSpecification = ["coalesce", ["feature-state", "change"], 0];
  return ["case", ["!", ["boolean", ["feature-state", "any"], false]], "rgba(0,0,0,0)",
    ["<=", v, -5], CHANGE[0].color, ["<=", v, -2], CHANGE[1].color, ["<=", v, -1], CHANGE[2].color,
    ["==", v, 0], CHANGE[3].color, ["<=", v, 1], CHANGE[4].color, ["<=", v, 4], CHANGE[5].color, CHANGE[6].color];
}

function style(data: Atlas): StyleSpecification {
  return {version: 8, sources: {
    context: {type: "geojson", data: data.context},
    districts: {type: "geojson", data: data.districts, promoteId: "id"},
    grid: {type: "geojson", data: data.grid, promoteId: "id"},
    locations: {type: "geojson", data: empty},
  }, layers: [
    {id: "base", type: "background", paint: {"background-color": background}},
    {id: "land", type: "fill", source: "districts", paint: {"fill-color": "#27353e"}},
    {id: "green", type: "fill", source: "context", filter: ["==", "kind", "green"], paint: {"fill-color": "#2a3f3b"}},
    {id: "buildings", type: "fill", source: "context", filter: ["==", "kind", "building"], minzoom: 12, paint: {"fill-color": "#3d4a52", "fill-opacity": 0.7}},
    {id: "water", type: "fill", source: "context", filter: ["==", "kind", "water"], paint: {"fill-color": "#142b3a"}},
    {id: "rivers", type: "line", source: "context", filter: ["==", "kind", "river"], paint: {"line-color": "#1c4050", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1, 16, 5]}},
    {id: "minor", type: "line", source: "context", filter: ["==", "kind", "street"], minzoom: 11, paint: {"line-color": "#46535a", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 0.3, 13, 1, 16, 3]}},
    {id: "major-casing", type: "line", source: "context", filter: ["==", "kind", "road"], paint: {"line-color": "#232e35", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1.4, 14, 4.5, 17, 9]}},
    {id: "major", type: "line", source: "context", filter: ["==", "kind", "road"], paint: {"line-color": "#69767c", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.8, 14, 2.1, 17, 5]}},
    {id: "grid-hit", type: "fill", source: "grid", paint: {"fill-color": "#ffffff", "fill-opacity": 0}},
    {id: "density-fill", type: "fill", source: "grid", layout: {visibility: "none"}, paint: {"fill-color": densityColor(), "fill-opacity": ["interpolate", ["linear"], ["zoom"], 12, 0.8, 15, 0.4]}},
    {id: "change-fill", type: "fill", source: "grid", layout: {visibility: "none"}, paint: {"fill-color": changeColor(), "fill-opacity": ["interpolate", ["linear"], ["zoom"], 12, 0.85, 15, 0.4]}},
    {id: "grid-lines", type: "line", source: "grid", layout: {visibility: "none"}, minzoom: 11, paint: {"line-color": "#9fb1b1", "line-width": 0.5, "line-opacity": 0.35}},
    {id: "active", type: "line", source: "districts", filter: ["==", "id", ""], paint: {"line-color": "#f2f5f4", "line-width": 2}},
    {id: "district-lines", type: "line", source: "districts", paint: {"line-color": "#a8b7b7", "line-opacity": 0.42, "line-dasharray": [4, 4], "line-width": 0.8}},
    {id: "selected-cell", type: "line", source: "grid", filter: ["==", "id", ""], paint: {"line-color": "#ffffff", "line-width": 2.6}},
    {id: "points", type: "circle", source: "locations", paint: {
      "circle-color": ["match", ["get", "kind"], "cafe", COLORS.cafe, COLORS.restaurant],
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 2, 12, 3, 14, 4.6, 17, 7],
      "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 9, 0.5, 14, 1.5], "circle-stroke-color": background}},
  ]};
}

type Props = {
  data: Atlas; index: number; base: number; filter: Filter; layer: Layer; selection: Selection;
  onCell: (cell: string) => void;
};

export default function MapView({data, index, base, filter, layer, selection, onCell}: Props) {
  const host = useRef<HTMLDivElement>(null);
  const map = useRef<GLMap | null>(null);
  const popup = useRef<maplibregl.Popup | null>(null);
  const onHit = useRef(onCell);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => { onHit.current = onCell; }, [onCell]);

  useEffect(() => {
    if (!host.current) return;
    let m: GLMap;
    try {
      m = new maplibregl.Map({container: host.current, style: style(data), center: [25.25, 54.69], zoom: 10.6,
        minZoom: 9, maxZoom: 17.5, maxBounds: [[24.71, 54.30], [25.83, 55.06]], attributionControl: false,
        dragRotate: false, pitchWithRotate: false, touchPitch: false, cooperativeGestures: false,
        locale: {"Map.Title": "Map of cafés and restaurants mapped in OpenStreetMap, Vilnius"}});
    } catch (e) {
      setError(e instanceof Error ? e.message : "WebGL is unavailable in this browser.");
      return;
    }
    map.current = m;
    m.touchZoomRotate.disableRotation();
    m.addControl(new maplibregl.AttributionControl({compact: true, customAttribution: ATTRIBUTION}), "bottom-left");
    m.addControl(new maplibregl.ScaleControl({maxWidth: 90, unit: "metric"}), "bottom-left");
    // District labels as HTML markers (the offline style ships no glyph server), with simple
    // collision handling: elderships with more mapped venues keep their label; overlapping others are hidden.
    const venues = (id: string) => {
      const s = data.insights.districts[id];
      return s ? s.cafe[s.cafe.length - 1] + s.restaurant[s.restaurant.length - 1] : 0;
    };
    const labels = [...data.districts.features].sort((a, b) => venues(b.properties.id) - venues(a.properties.id)).map(f => {
      const el = document.createElement("div");
      el.className = "district-label";
      el.textContent = f.properties.name;
      el.setAttribute("aria-hidden", "true");
      new maplibregl.Marker({element: el}).setLngLat(f.properties.center).addTo(m);
      return {el, center: f.properties.center};
    });
    const declutter = () => {
      const placed: DOMRect[] = [];
      for (const l of labels) {
        l.el.style.visibility = "visible";
        const r = l.el.getBoundingClientRect();
        const pad = 4;
        const hit = placed.some(p => r.left - pad < p.right && r.right + pad > p.left && r.top - pad < p.bottom && r.bottom + pad > p.top);
        l.el.style.visibility = hit ? "hidden" : "visible";
        if (!hit) placed.push(r);
      }
    };
    m.on("moveend", declutter);
    m.on("load", declutter);
    m.on("load", () => {
      setReady(true);
      m.getCanvas().setAttribute("aria-label", "Map of Vilnius. Use the panel controls or neighbourhood search to explore.");
    });
    m.on("error", e => { if (e.error?.message?.includes("WebGL")) setError(e.error.message); });
    m.on("webglcontextlost", () => setError("The browser dropped the map's graphics context."));
    m.on("click", e => {
      const point = m.queryRenderedFeatures(e.point, {layers: ["points"]})[0];
      if (point?.properties?.name) {
        popup.current?.remove();
        const el = document.createElement("div");
        el.className = "popup";
        const strong = document.createElement("strong");
        strong.textContent = String(point.properties.name);
        const span = document.createElement("span");
        span.textContent = point.properties.kind === "cafe" ? "Café" : "Restaurant";
        el.append(strong, span);
        popup.current = new maplibregl.Popup({closeButton: false, offset: 8, maxWidth: "240px"})
          .setLngLat((point.geometry as GeoJSON.Point).coordinates as [number, number]).setDOMContent(el).addTo(m);
      }
      const hit = m.queryRenderedFeatures(e.point, {layers: ["grid-hit"]})[0];
      if (hit?.properties?.id) onHit.current(String(hit.properties.id));
    });
    m.on("mouseenter", "points", () => { m.getCanvas().style.cursor = "pointer"; });
    m.on("mouseleave", "points", () => { m.getCanvas().style.cursor = ""; });
    const resize = new ResizeObserver(() => m.resize());
    resize.observe(host.current);
    return () => { resize.disconnect(); popup.current?.remove(); m.remove(); map.current = null; setReady(false); };
  }, [data, attempt]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const latest = index === data.snapshots.length - 1;
    const rows = data.snapshots[index].rows.filter(r => filter === "all" || filter === r[1]);
    (m.getSource("locations") as GeoJSONSource).setData({type: "FeatureCollection", features: rows.map(r => ({
      type: "Feature", geometry: {type: "Point", coordinates: [r[2], r[3]]},
      properties: {kind: r[1], name: latest ? (data.names[r[0]] ?? "Unnamed in OpenStreetMap") : ""}}))});
    m.setFilter("active", ["==", ["get", "id"], selection.district ?? ""]);
    m.setFilter("selected-cell", ["==", ["get", "id"], selection.cell ?? ""]);
    m.setLayoutProperty("density-fill", "visibility", layer === "density" || layer === "register" ? "visible" : "none");
    m.setLayoutProperty("change-fill", "visibility", layer === "change" ? "visible" : "none");
    m.setLayoutProperty("grid-lines", "visibility", layer === "points" ? "none" : "visible");
    // Venue dots always render when zoomed in, so a square's contents stay visible under grid layers.
    m.setLayoutProperty("points", "visibility", "visible");
    m.setLayerZoomRange("points", layer === "points" ? 0 : 13.5, 24);
    m.removeFeatureState({source: "grid"});
    if (layer === "points") return;
    if (layer === "register") {
      const reg = data.register;
      if (reg) for (const [id, s] of Object.entries(reg.cells)) {
        const now = s[s.length - 1];
        if (now > 0) m.setFeatureState({source: "grid", id}, {count: now});
      }
      return;
    }
    for (const [id, s] of Object.entries(data.insights.cells)) {
      const now = seriesTotal(s, index, filter), then = seriesTotal(s, base, filter);
      if (layer === "density" && now > 0) m.setFeatureState({source: "grid", id}, {count: now});
      if (layer === "change" && (now > 0 || then > 0)) m.setFeatureState({source: "grid", id}, {change: now - then, any: true});
    }
  }, [data, index, base, filter, layer, selection, ready]);

  const {district, cell} = selection;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const narrow = window.matchMedia("(max-width: 760px)").matches;
    const padding = narrow ? {left: 24, right: 24, top: 120, bottom: Math.round(window.innerHeight * 0.45)}
      : {left: 40, right: 440, top: 96, bottom: 48};
    if (cell) {
      const f = data.grid.features.find(g => g.properties.id === cell);
      if (!f) return;
      const ring = (f.geometry.type === "Polygon" ? f.geometry.coordinates : f.geometry.coordinates.flat()).flat() as [number, number][];
      const lng = ring.map(p => p[0]), lat = ring.map(p => p[1]);
      const box: [number, number, number, number] = [Math.min(...lng), Math.min(...lat), Math.max(...lng), Math.max(...lat)];
      const bounds = m.getBounds();
      if (!bounds.contains([box[0], box[1]]) || !bounds.contains([box[2], box[3]]) || m.getZoom() < 12.5)
        m.fitBounds(box, {padding, maxZoom: 14.6, duration: reduce ? 0 : 450});
      return;
    }
    const region = data.districts.features.find(f => f.properties.id === district);
    const bounds = region?.properties.bbox ?? data.districts.features.reduce<[number, number, number, number]>((b, f) => {
      const [x, y, X, Y] = f.properties.bbox;
      return [Math.min(x, b[0]), Math.min(y, b[1]), Math.max(X, b[2]), Math.max(Y, b[3])];
    }, [180, 90, -180, -90]);
    m.fitBounds(bounds, {padding, maxZoom: 14.3, duration: reduce ? 0 : 450});
  }, [data, district, cell, ready]);

  return <>
    <div className="map-host" ref={host} />
    {!ready && !error && <div className="map-loading" role="status">Drawing the map…</div>}
    {error && <div className="map-error" role="alert">
      <p>The map could not be drawn ({error}). The panel’s counts, charts and search still work.</p>
      <button type="button" onClick={() => { setError(null); setAttempt(n => n + 1); }}><RotateCcw size={15} aria-hidden /> Retry map</button>
    </div>}
    <div className="map-tools">
      <button type="button" aria-label="Zoom in" onClick={() => map.current?.zoomIn()}><Plus size={18} aria-hidden /></button>
      <button type="button" aria-label="Zoom out" onClick={() => map.current?.zoomOut()}><Minus size={18} aria-hidden /></button>
    </div>
  </>;
}
