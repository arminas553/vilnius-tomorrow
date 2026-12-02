"use client";
import {ChevronDown, ChevronUp, Info, Lock, RotateCcw} from "lucide-react";
import dynamic from "next/dynamic";
import {useCallback, useEffect, useMemo, useRef, useState} from "react";
import {SnapshotColumns} from "./Charts";
import {
  type Atlas, CHANGE, cellLabel, cellSeries, COLORS, DENSITY, type Filter, fetchAtlas, formatDate, hotspots,
  type Kind, LABELS, type Layer, type Selection, type Series, seriesTotal, shortDate, signed, type View,
} from "./data";
import Methodology from "./Methodology";
import Search from "./Search";

const MapView = dynamic(() => import("./MapView"), {ssr: false, loading: () => <div className="map-loading" role="status">Loading map…</div>});

function Segmented<T extends string>({label, value, options, onChange}: {
  label: string; value: T; options: {value: T; label: string; disabled?: boolean}[]; onChange: (v: T) => void;
}) {
  return <fieldset className="segmented">
    <legend className="sr-only">{label}</legend>
    {options.map(o => <label key={o.value} className={`${o.value === value ? "on" : ""}${o.disabled ? " disabled" : ""}`}>
      <input type="radio" name={label} value={o.value} checked={o.value === value} disabled={o.disabled}
        onChange={() => onChange(o.value)} aria-describedby={o.disabled ? `${o.value}-why` : undefined} />
      {o.label}
      {o.disabled && <span id={`${o.value}-why`} className="sr-only">(available in the Past view)</span>}
    </label>)}
  </fieldset>;
}

function Legend({layer, filter}: {layer: Layer; filter: Filter}) {
  if (layer === "register") return <figure className="scale">
    <figcaption className="scale-title">Active registered café/restaurant premises per 500 m square (VMVT)</figcaption>
    <ul>{DENSITY.map(d => <li key={d.label}><i style={{background: d.color}} />{d.label}</li>)}
      <li><i className="none" />0 (none registered)</li></ul>
  </figure>;
  if (layer === "points") return <ul className="legend map-legend" aria-label="Map legend">
    {(filter === "all" ? (["cafe", "restaurant"] as Kind[]) : [filter]).map(k =>
      <li key={k}><i className="dot" style={{background: COLORS[k]}} />{k === "cafe" ? "Café" : "Restaurant"}</li>)}
  </ul>;
  if (layer === "density") return <figure className="scale">
    <figcaption className="scale-title">Mapped venues per 500 m square</figcaption>
    <ul>{DENSITY.map(d => <li key={d.label}><i style={{background: d.color}} />{d.label}</li>)}
      <li><i className="none" />0 (none mapped)</li></ul>
  </figure>;
  return <figure className="scale">
    <figcaption className="scale-title">Change in mapped venues per 500 m square</figcaption>
    <ul>{CHANGE.map(d => <li key={d.label}><i style={{background: d.color}} />{d.label}</li>)}
      <li><i className="none" />none mapped on either date</li></ul>
  </figure>;
}

function RegisterCheck({register, selection, osmNow, osmDate, scopeName}: {
  register: NonNullable<Atlas["register"]>; selection: Selection; osmNow: number; osmDate: string; scopeName: string;
}) {
  const series = selection.cell ? (register.cells[selection.cell] ?? register.dates.map(() => 0))
    : selection.district ? (register.districts[selection.district] ?? register.dates.map(() => 0)) : register.city;
  const last = register.dates.length - 1;
  return <section aria-labelledby="reg-h">
    <h3 id="reg-h">Official register cross-check</h3>
    <p className="muted small">Café and restaurant premises listed as <em>active</em> in the State Food and Veterinary Service (VMVT)
      register, geocoded to an official address point ({Math.round(register.geocode_rate[last] * 100)}% matched citywide).
      A stock of active premises, not openings.</p>
    <table className="data-table">
      <thead><tr><th scope="col">Date</th><th scope="col">Source</th><th scope="col">{scopeName}</th></tr></thead>
      <tbody>
        {register.dates.map((d, i) => <tr key={d}><th scope="row">{formatDate(d)}</th><td>{register.labels[i].replace("VMVT ", "")}</td><td>{series[i]}</td></tr>)}
        <tr><th scope="row">{formatDate(osmDate)}</th><td>OpenStreetMap (mapped)</td><td>{osmNow}</td></tr>
      </tbody>
    </table>
  </section>;
}

export default function Explorer() {
  const [data, setData] = useState<Atlas | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [view, setView] = useState<View>("present");
  const [index, setIndex] = useState(0);
  const [base, setBase] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [layer, setLayer] = useState<Layer>("points");
  const [selection, setSelection] = useState<Selection>({district: null, cell: null});
  const [about, setAbout] = useState(false);
  const [sheet, setSheet] = useState(true);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    setError(null);
    fetchAtlas().then(d => {
      if (!live) return;
      const last = d.snapshots.length - 1;
      const b = d.insights.dates.indexOf("2016-01-01");
      setData(d); setIndex(last); setBase(Math.max(b, 0));
    }).catch(e => live && setError(e instanceof Error ? e.message : String(e)));
    return () => { live = false; };
  }, [attempt]);

  // Keep the comparison snapshot strictly earlier than the displayed one.
  useEffect(() => { if (base >= index && index > 0) setBase(index - 1); }, [base, index]);

  const latest = data ? data.snapshots.length - 1 : 0;
  const switchView = useCallback((v: View) => {
    setView(v);
    if (v === "present") { setIndex(latest); if (layer === "change") setLayer("points"); }
    if (v === "past" && (layer === "points" || layer === "register")) setLayer("change");
  }, [latest, layer]);

  const onCell = useCallback((cell: string) => {
    setSelection(s => ({district: s.district, cell: s.cell === cell ? null : cell}));
    setSheet(true);
  }, []);

  const districtsById = useMemo(() => new Map(data?.districts.features.map(f => [f.properties.id, f.properties]) ?? []), [data]);

  if (error) return <main className="fatal" role="alert">
    <h1>Vilnius Tomorrow</h1>
    <p>The observation files could not be loaded: {error}</p>
    <p>No substitute numbers are shown. Check that <code>web/public/data</code> was exported (<code>make export</code>) and retry.</p>
    <button type="button" onClick={() => setAttempt(a => a + 1)}><RotateCcw size={15} aria-hidden /> Retry</button>
  </main>;
  if (!data) return <main className="fatal" aria-busy="true"><p role="status">Loading the Vilnius atlas…</p></main>;

  const {insights, status} = data;
  const dates = insights.dates;
  const forecastOn = status.audit.gate === "PASS" && status.forecast !== null;
  const district = selection.district ? districtsById.get(selection.district) : undefined;
  const cellDistrict = selection.cell ? districtsById.get(insights.cell_district[selection.cell] ?? "") : undefined;
  const series: Series = selection.cell ? cellSeries(insights, selection.cell)
    : selection.district ? (insights.districts[selection.district] ?? {cafe: dates.map(() => 0), restaurant: dates.map(() => 0)})
      : insights.city;
  const now = seriesTotal(series, index, filter), then = seriesTotal(series, base, filter);
  const scopeName = selection.cell ? cellLabel(selection.cell) : district ? district.name : "All Vilnius";
  const hot = hotspots(insights, base, index, filter)
    .filter(h => !selection.district || h.district === selection.district);
  const turn = insights.turnover[index];
  const date = dates[index];
  const filterWord = filter === "all" ? "cafés and restaurants" : LABELS[filter].toLowerCase();
  const venues = selection.cell ? data.snapshots[index].rows.filter(r => r[5] === selection.cell && (filter === "all" || r[1] === filter)) : [];

  return <div className={`app view-${view}`}>
    <div className="left-stack">
    <header className="topbar">
      <div className="brand">
        <span className="mark" aria-hidden>VT</span>
        <div><h1>Vilnius Tomorrow</h1><p>How the city’s café and restaurant map has changed</p></div>
      </div>
      <nav className="views" aria-label="Time view">
        {(["past", "present", "future"] as View[]).map(v => {
          const locked = v === "future" && !forecastOn;
          return <button key={v} type="button" aria-pressed={view === v} className={view === v ? "on" : undefined}
            onClick={() => switchView(v)} aria-describedby={locked ? "future-locked" : undefined}>
            {locked && <Lock size={13} aria-hidden />}{v[0].toUpperCase() + v.slice(1)}
          </button>;
        })}
        <span id="future-locked" className="sr-only">Forecasts are disabled: the data audit did not pass.</span>
      </nav>
      <Search districts={data.districts.features.map(f => f.properties)} value={selection.district}
        onSelect={id => { setSelection({district: id, cell: null}); setSheet(true); }} />
      <button type="button" className="about-btn" aria-label="Method and sources" onClick={() => setAbout(true)}><Info size={16} aria-hidden /><span className="about-label">Method &amp; sources</span></button>
    </header>
    <div className="stamp" aria-live="polite">
      <span className="stamp-label">{layer === "register" ? "Register retrieved" : view === "present" ? "Latest snapshot" : layer === "change" ? "Change shown" : "Snapshot"}</span>
      <strong>{layer === "register" && data.register ? formatDate(data.register.dates[data.register.dates.length - 1])
        : layer === "change" && view !== "present" ? `${formatDate(dates[base])} → ${formatDate(date)}` : formatDate(date)}</strong>
      <span className="stamp-note">{layer === "register" ? "VMVT register, active premises" : "OpenStreetMap, as mapped on that date"}</span>
    </div>
    </div>

    <main className="stage">
      <MapView data={data} index={index} base={base} filter={filter} layer={layer} selection={selection} onCell={onCell} />
      <Legend layer={layer} filter={filter} />
    </main>

    <aside className={`panel ${sheet ? "open" : "closed"}`} aria-label="Details" ref={panel}>
      <button type="button" className="sheet-toggle" aria-expanded={sheet} onClick={() => setSheet(s => !s)}>
        {sheet ? <ChevronDown size={18} aria-hidden /> : <ChevronUp size={18} aria-hidden />}
        <span>{sheet ? "Hide details" : `${scopeName}: ${now} ${filterWord}`}</span>
      </button>
      <div className="panel-body">
        {view === "future" && !forecastOn ? <section className="future-off" aria-labelledby="future-h">
          <h2 id="future-h"><Lock size={18} aria-hidden /> No forecast is published</h2>
          <p>{status.audit.summary}</p>
          <ul>{status.audit.reasons.map(r => <li key={r}>{r}</li>)}</ul>
          <p>{status.model.summary}</p>
          <p className="muted">Audit decided {status.audit.decided}. The Past and Present views show only observed data.</p>
          <button type="button" className="primary" onClick={() => switchView("past")}>Explore the observed history</button>
          <button type="button" className="link" onClick={() => setAbout(true)}>Read the full method</button>
        </section> : <>
          <section className="scope" aria-labelledby="scope-h">
            <p className="eyebrow">{selection.cell ? (cellDistrict ? `${cellDistrict.name} · 500 m square` : "500 m square") : district ? <span lang="lt">{district.official_name}</span> : "Whole municipality · 21 elderships"}</p>
            <h2 id="scope-h">{scopeName}</h2>
            {(selection.cell || selection.district) && <div className="crumbs">
              {selection.cell && selection.district && <button type="button" className="link" onClick={() => setSelection(s => ({...s, cell: null}))}>Back to {district?.name}</button>}
              <button type="button" className="link" onClick={() => setSelection({district: null, cell: null})}>Show all Vilnius</button>
            </div>}
          </section>

          {view === "past" && <section className="controls" aria-label="Time controls">
            <label className="field" htmlFor="snap">
              <span>Snapshot <strong>{formatDate(date)}</strong></span>
              <input id="snap" type="range" min={0} max={latest} step={1} value={index}
                aria-valuetext={formatDate(date)} onChange={e => setIndex(Number(e.target.value))} />
              <span className="range-ends" aria-hidden><span>{shortDate(dates[0])}</span><span>{shortDate(dates[latest])}</span></span>
            </label>
            {layer === "change" && <label className="field" htmlFor="base">
              <span>Compare with</span>
              <select id="base" value={base} onChange={e => setBase(Number(e.target.value))}>
                {dates.map((d, i) => <option key={d} value={i} disabled={i >= index}>{formatDate(d)}</option>)}
              </select>
            </label>}
          </section>}

          <section className="controls" aria-label="Map layers">
            <Segmented label="Map layer" value={layer} onChange={setLayer} options={view === "present" && data.register ? [
              {value: "points", label: "Venues"}, {value: "density", label: "Density"}, {value: "register", label: "Register"}] : [
              {value: "points", label: "Venues"}, {value: "density", label: "Density"},
              {value: "change", label: "Change", disabled: view === "present"}]} />
            <Segmented label="Category" value={filter} onChange={setFilter} options={[
              {value: "all", label: "All"}, {value: "cafe", label: "Cafés"}, {value: "restaurant", label: "Restaurants"}]} />
            <div className="inline-legend"><Legend layer={layer} filter={filter} /></div>
          </section>

          <section className="stats" aria-label="Key figures">
            <div className="stat"><span className="stat-v">{now}</span><span className="stat-l">{filterWord} mapped on {formatDate(date)}</span></div>
            {base < index && <div className="stat"><span className="stat-v">{signed(now - then)}</span><span className="stat-l">since {formatDate(dates[base])} ({then} then)</span></div>}
          </section>

          <SnapshotColumns title={`Mapped ${filterWord}, ${scopeName}`} dates={dates} series={series} filter={filter}
            highlight={index} onPick={i => { if (view !== "past") switchView("past"); setIndex(i); }}
            caption="Select a column to see the map on that date." />

          {selection.cell && <section aria-labelledby="venues-h">
            <h3 id="venues-h">In this square on {formatDate(date)}</h3>
            {venues.length === 0 ? <p className="muted">No {filterWord} were mapped here on this date. OpenStreetMap covers the whole city, so this is an observed zero for mapped venues, not missing data.</p>
              : <ul className="venues">{venues.map(r => <li key={r[0]}><i className="dot" style={{background: COLORS[r[1]]}} />
                <span>{index === latest ? (data.names[r[0]] ?? "Unnamed in OpenStreetMap") : `OSM ${r[0][0] === "n" ? "node" : "way"} ${r[0].slice(1)}`}</span>
                <small>{r[1] === "cafe" ? "Café" : "Restaurant"}</small></li>)}</ul>}
          </section>}

          {!selection.cell && base < index && <section aria-labelledby="hot-h">
            <h3 id="hot-h">Biggest gains, {shortDate(dates[base])} → {shortDate(date)}</h3>
            <p className="muted small">500 m squares ranked by the absolute increase in mapped {filterWord}; only squares with at least {insights.hotspot_rule.min_latest} at the later date. Not a forecast or a quality rating.</p>
            {hot.length === 0 ? <p className="muted">No square{selection.district ? " in this eldership" : ""} meets the rule for these dates.</p>
              : <ol className="hotspots">{hot.map(h => <li key={h.cell}>
                <button type="button" onClick={() => { setSelection(s => ({district: s.district, cell: h.cell})); }}>
                  <span className="hs-name">{districtsById.get(h.district ?? "")?.name ?? "Vilnius"}<small>{cellLabel(h.cell)}</small></span>
                  <span className="hs-v">{h.from} → {h.to} <strong>{signed(h.gain)}</strong></span>
                </button></li>)}</ol>}
          </section>}

          {!selection.cell && !selection.district && turn && view === "past" && <section aria-labelledby="turn-h">
            <h3 id="turn-h">Map turnover, {shortDate(turn.from)} → {shortDate(turn.to)}</h3>
            <dl className="turnover">
              <div><dt>Newly mapped</dt><dd>{turn.added}</dd></div>
              <div><dt>No longer mapped</dt><dd>{turn.removed}</dd></div>
              <div><dt>Still mapped</dt><dd>{turn.continuing}</dd></div>
            </dl>
            <p className="muted small">Venues are linked across snapshots by OpenStreetMap object, or by position within {insights.match_metres} m when an object was redrawn. Additions mix real openings with mappers catching up; removals mix closures with clean-ups.</p>
          </section>}

          {data.register && <RegisterCheck register={data.register} selection={selection} osmNow={seriesTotal(series, latest)}
            osmDate={dates[latest]} scopeName={scopeName} />}

          <p className="caveat"><Info size={14} aria-hidden /> Counts show what OpenStreetMap volunteers had mapped on each date. They are not official registrations, openings or closures, and early years are less complete.</p>
        </>}
      </div>
    </aside>
    <Methodology open={about} onClose={() => setAbout(false)} data={data} />
  </div>;
}
