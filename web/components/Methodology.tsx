"use client";
import {X} from "lucide-react";
import {useEffect, useRef} from "react";
import {type Atlas, formatDate} from "./data";

const MODEL_NAMES: Record<string, string> = {
  last_12_months: "Baseline: last 12 months repeat", five_year_rate: "Baseline: 5-year average rate",
  cell_training_mean: "Baseline: square's long-run mean", poisson_glm: "Poisson regression",
  catboost_poisson: "CatBoost (Poisson)", lightgbm_poisson: "LightGBM (Poisson)",
};
const pct = (x: number) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(1)}%`;

export default function Methodology({open, onClose, data}: {open: boolean; onClose: () => void; data: Atlas}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  const {insights, status, model} = data;
  const city = insights.dates.map((date, i) => ({date, cafe: insights.city.cafe[i], restaurant: insights.city.restaurant[i]}));
  // Escape closes the native dialog; the click handler only adds backdrop-click dismissal.
  // biome-ignore lint/a11y/useKeyWithClickEvents: keyboard dismissal is native (Escape).
  return <dialog ref={ref} className="about" aria-labelledby="about-h" onClose={onClose}
    onClick={e => { if (e.target === ref.current) onClose(); }}>
    <div className="about-inner">
      <header>
        <h2 id="about-h">Method, sources and limits</h2>
        <button type="button" className="icon" aria-label="Close" onClick={onClose}><X size={18} aria-hidden /></button>
      </header>

      <h3>What the map shows</h3>
      <p>{insights.measure} Each snapshot is a dated OpenStreetMap extract for Lithuania, clipped to the official Vilnius
        city municipality boundary and assigned to an eldership (seniūnija) and a 500 m × 500 m square of the national LKS-94 grid (EPSG:3346).
        Buildings mapped as areas are counted once at an interior point.</p>
      <p><strong>Not measured:</strong> {insights.not_measured} A rising count can mean new venues or more thorough mapping;
        a falling count can mean closures or data clean-up. Early snapshots are less complete than recent ones.</p>

      <h3>Forecast status</h3>
      <p><strong>Data audit: {status.audit.gate}</strong> ({status.audit.decided}). {status.audit.summary}</p>
      <ul>{status.audit.reasons.map(r => <li key={r}>{r}</li>)}</ul>
      <p><strong>Model:</strong> {status.model.summary}</p>
      {model && <>
        <h3>Retrospective model test (history only)</h3>
        <p>Question tested: could past licence records have anticipated where new licensed cafés and restaurants appeared in
          the following 12 months? Test window {model.test_window}, {model.events} new-premises events, {model.resolution_m} m squares.
          Lower mean absolute error (MAE) is better.</p>
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th scope="col">Method</th><th scope="col">MAE per square</th><th scope="col">Hits in top {model.precision_at_k.k}</th></tr></thead>
          <tbody>{[model.best_baseline, model.model].map(k => <tr key={k}>
            <th scope="row">{MODEL_NAMES[k] ?? k}</th><td>{model.mae[k].toFixed(4)}</td>
            <td>{Math.round(model.precision_at_k[k] * model.precision_at_k.k)}</td></tr>)}</tbody>
        </table></div>
        <p>MAE improvement over the baseline (positive means the model was better): <strong>{pct(model.relative_mae_improvement)}</strong> (spatial block-bootstrap
          90% range {pct(model.bootstrap_p05_p95[0])} to {pct(model.bootstrap_p05_p95[1])}).
          {model.passes_heuristic ? " This met" : " This did not meet"} the pre-declared bar of a 5% improvement that holds under resampling.
          Either way, the licence data stop in 2019, so the model is not used to forecast today.</p>
      </>}

      <h3>Snapshots used</h3>
      <div className="table-wrap"><table className="data-table">
        <thead><tr><th scope="col">Extract date</th><th scope="col">Cafés</th><th scope="col">Restaurants</th><th scope="col">Total</th></tr></thead>
        <tbody>{city.map(c => <tr key={c.date}><th scope="row">{formatDate(c.date)}</th><td>{c.cafe}</td><td>{c.restaurant}</td><td>{c.cafe + c.restaurant}</td></tr>)}</tbody>
      </table></div>

      <h3>Definitions</h3>
      <dl className="defs">
        <dt>Mapped venue</dt><dd>An OpenStreetMap node or closed way tagged <code>amenity=cafe</code> or <code>amenity=restaurant</code>, not tagged <code>access=no/private</code>, <code>disused=yes</code> or <code>abandoned=yes</code>.</dd>
        <dt>Change</dt><dd>Count at the later snapshot minus count at the earlier snapshot, per 500 m square. Squares with no venue on either date are left blank.</dd>
        <dt>Biggest gains</dt><dd>{insights.hotspot_rule.rank}; squares need at least {insights.hotspot_rule.min_latest} venues at the later date; ties broken by {insights.hotspot_rule.ties}. Top {insights.hotspot_rule.top}.</dd>
        <dt>Map turnover</dt><dd>Venues linked across consecutive snapshots by OpenStreetMap object identifier, or by position within {insights.match_metres} m when an object was redrawn.</dd>
      </dl>

      <h3>Sources and licences</h3>
      <ul className="sources">
        <li>Venues, streets, buildings, water and green space: © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>, ODbL 1.0; dated extracts from <a href="https://download.geofabrik.de/europe/lithuania.html" target="_blank" rel="noreferrer">Geofabrik</a>.</li>
        <li>Municipality and eldership boundaries: VĮ Registrų centras, Address Register (<a href="https://data.gov.lt/datasets/1345/" target="_blank" rel="noreferrer">municipalities</a>, <a href="https://data.gov.lt/datasets/1346/" target="_blank" rel="noreferrer">elderships</a>), CC BY 4.0.</li>
        <li>Food-business registers examined for forecasting: State Food and Veterinary Service (VMVT) via <a href="https://data.gov.lt/" target="_blank" rel="noreferrer">data.gov.lt</a>. See the data audit report in the project repository.</li>
        <li>Historical alcohol-licence register used for the retrospective test: City of Vilnius, <a href="https://github.com/vilnius/licenses-and-permits" target="_blank" rel="noreferrer">licenses-and-permits</a> (published by the municipality; only aggregate results are shown).</li>
        <li>Address points for geocoding register addresses: Vilnius City Municipality open address-point layer.</li>
      </ul>
      <p className="muted small">All map data is served from this site; no third-party map tiles or trackers are loaded. Venue names come from the OpenStreetMap <code>name</code> tag for the latest snapshot only. Built {formatDate(status.generated)}.</p>
    </div>
  </dialog>;
}
