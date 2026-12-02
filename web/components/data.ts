import type {FeatureCollection, Geometry, MultiPolygon, Polygon} from "geojson";

export type Kind = "cafe" | "restaurant";
export const KINDS: Kind[] = ["cafe", "restaurant"];
/** [osm_id, category, lon, lat, eldership id, 500 m cell id] */
export type Row = [string, Kind, number, number, string | null, string];
export type Snapshot = {date: string; edition: string; rows: Row[]};
export type District = {
  id: string; name: string; official_name: string;
  center: [number, number]; bbox: [number, number, number, number]; area_km2: number;
};
export type Districts = FeatureCollection<Polygon | MultiPolygon, District>;
export type Grid = FeatureCollection<Polygon | MultiPolygon, {id: string; area_m2: number}>;
export type Context = FeatureCollection<Geometry, {kind: string; name?: string}>;
export type Series = Record<Kind, number[]>;
export type Turnover = {
  from: string; to: string; continuing: number; same_object: number;
  matched_by_position: number; added: number; removed: number;
};
export type Hotspot = {cell: string; district: string | null; from: number; to: number; gain: number};
export type Insights = {
  measure: string; not_measured: string; dates: string[];
  city: Series; districts: Record<string, Series>;
  cells: Record<string, Series & {district: string | null}>;
  cells_total: number; cell_district: Record<string, string | null>;
  turnover: (Turnover | null)[];
  hotspot_rule: {rank: string; min_latest: number; top: number; ties: string};
  hotspots: Record<string, {from: string; to: string; cells: Hotspot[]; eligible: number}>;
  match_metres: number; attribution: string;
};
export type Status = {
  generated: string;
  audit: {gate: "PASS" | "FAIL"; decided: string; summary: string; reasons: string[]};
  model: {state: string; summary: string};
  forecast: null | {asOf: string; horizon: string};
};
export type Register = {
  dates: string[]; labels: string[]; measure: string; city: number[]; eligible: number[]; geocode_rate: number[];
  districts: Record<string, number[]>; cells: Record<string, number[]>; attribution: string;
};
export type Atlas = {
  snapshots: Snapshot[]; names: Record<string, string>;
  districts: Districts; grid: Grid; context: Context; insights: Insights; status: Status; register: Register | null;
  model: ModelSummary | null;
};
/** Summary of the retrospective backtest written by ml/train.py. Historical evidence only, never a forecast. */
export type ModelSummary = {
  test_window: string; resolution_m: number; events: number; best_baseline: string; model: string;
  mae: Record<string, number>; relative_mae_improvement: number; bootstrap_p05_p95: [number, number];
  precision_at_k: Record<string, number>; passes_heuristic: boolean; forecast_released: false;
};
export type View = "past" | "present" | "future";
export type Layer = "points" | "density" | "change" | "register";
export type Filter = "all" | Kind;
export type Selection = {district: string | null; cell: string | null};

export const COLORS: Record<Kind, string> = {cafe: "#e76624", restaurant: "#00a888"};
export const LABELS: Record<Kind, string> = {cafe: "Cafés", restaurant: "Restaurants"};

/** Density ramp (validated single-hue ordinal ramp on the #1c2a32 surface). */
export const DENSITY: {min: number; color: string; label: string}[] = [
  {min: 1, color: "#2f6e6a", label: "1–2"},
  {min: 3, color: "#3a998b", label: "3–9"},
  {min: 10, color: "#62c9ab", label: "10–24"},
  {min: 25, color: "#a9e8cf", label: "25+"},
];
/** Diverging change scale: blue = fewer mapped, orange = more mapped, grey = unchanged. */
export const CHANGE: {min: number; max: number; color: string; label: string}[] = [
  {min: -Infinity, max: -5, color: "#6aabf1", label: "−5 or less"},
  {min: -4, max: -2, color: "#3f78b8", label: "−4 to −2"},
  {min: -1, max: -1, color: "#2b4f73", label: "−1"},
  {min: 0, max: 0, color: "#4a5960", label: "no change"},
  {min: 1, max: 1, color: "#7a4a33", label: "+1"},
  {min: 2, max: 4, color: "#c0622f", label: "+2 to +4"},
  {min: 5, max: Infinity, color: "#f08a4b", label: "+5 or more"},
];

export function cellSeries(insights: Insights, cell: string): Series {
  const s = insights.cells[cell];
  const n = insights.dates.length;
  return s ? {cafe: s.cafe, restaurant: s.restaurant} : {cafe: Array(n).fill(0), restaurant: Array(n).fill(0)};
}

export function seriesTotal(s: Series, i: number, filter: Filter = "all") {
  return filter === "all" ? s.cafe[i] + s.restaurant[i] : s[filter][i];
}

/** Same rule as scripts/export_atlas.py::hotspots, evaluated for any pair of snapshots. */
export function hotspots(insights: Insights, base: number, to: number, filter: Filter = "all"): Hotspot[] {
  const rule = insights.hotspot_rule;
  const out: Hotspot[] = [];
  for (const [cell, s] of Object.entries(insights.cells)) {
    const a = seriesTotal(s, base, filter), b = seriesTotal(s, to, filter);
    if (b >= rule.min_latest && b - a > 0) out.push({cell, district: s.district, from: a, to: b, gain: b - a});
  }
  out.sort((x, y) => y.gain - x.gain || y.to - x.to || (x.cell < y.cell ? -1 : 1));
  return out.slice(0, rule.top);
}

export function fold(text: string) {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLocaleLowerCase("en");
}

export function formatDate(date: string) {
  return new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "short", year: "numeric", timeZone: "UTC"})
    .format(new Date(`${date}T00:00:00Z`));
}
export function shortDate(date: string) {
  return date.endsWith("-01-01") ? date.slice(0, 4)
    : new Intl.DateTimeFormat("en-GB", {month: "short", year: "numeric", timeZone: "UTC"}).format(new Date(`${date}T00:00:00Z`));
}
export function signed(n: number) {
  return n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : "0";
}
export function cellLabel(id: string) {
  const m = /^E(\d+)N(\d+)$/.exec(id);
  return m ? `500 m square ${(Number(m[1]) / 1000).toFixed(1)} E · ${(Number(m[2]) / 1000).toFixed(1)} N` : id;
}

async function get(path: string) {
  const response = await fetch(`/data/${path}`);
  if (!response.ok) throw new Error(`Missing ${path} (HTTP ${response.status})`);
  return response.json();
}

export async function fetchAtlas(): Promise<Atlas> {
  const optional = (file: string) => fetch(`/data/${file}`).then(r => (r.ok ? r.json() : null)).catch(() => null);
  const extras = Promise.all([optional("register.json"), optional("model.json")]);
  const [atlas, districts, grid, context, insights, status] = await Promise.all(
    ["atlas.json", "districts.geojson", "grid.geojson", "context.geojson", "insights.json", "status.json"].map(get));
  const [register, model] = (await extras) as [Register | null, ModelSummary | null];
  if (!atlas.snapshots?.length || !insights.dates?.length) throw new Error("The observation files are empty.");
  if ([districts, grid, context].some(f => !f.features?.length)) throw new Error("A geography layer is empty.");
  return {snapshots: atlas.snapshots, names: atlas.present_names ?? {}, districts, grid, context, insights, status, register, model};
}
