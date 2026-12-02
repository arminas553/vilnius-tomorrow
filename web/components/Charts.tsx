"use client";
import {useId, useState} from "react";
import {COLORS, type Filter, KINDS, type Kind, LABELS, type Series, shortDate} from "./data";

/** Rectangle with 4px rounding on the top (data) end only, anchored to the baseline. */
function topRounded(x: number, y: number, w: number, h: number, r = 3) {
  if (h <= 0) return "";
  const rr = Math.min(r, h, w / 2);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

function niceMax(v: number) {
  if (v <= 4) return 4;
  const step = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * step >= v) return m * step;
  return 10 * step;
}

type Props = {
  title: string; dates: string[]; series: Series; filter: Filter;
  highlight?: number; onPick: (i: number) => void; height?: number; caption?: string;
};

/** Stacked columns, one per snapshot. Hover/focus shows a tooltip; a table view is always available. */
export function SnapshotColumns({title, dates, series, filter, highlight, onPick, height = 150, caption}: Props) {
  const kinds: Kind[] = filter === "all" ? KINDS : [filter];
  const totals = dates.map((_, i) => kinds.reduce((s, k) => s + series[k][i], 0));
  const max = niceMax(Math.max(1, ...totals));
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const id = useId();
  const W = 340, H = height, left = 30, right = 6, top = 14, bottom = 22;
  const plotW = W - left - right, plotH = H - top - bottom;
  const slot = plotW / dates.length, bar = Math.max(4, Math.min(18, slot * 0.62));
  const y = (v: number) => top + plotH - (v / max) * plotH;
  const ticks = [0, max / 2, max];
  const active = hover ?? highlight ?? dates.length - 1;
  const labelEvery = dates.length > 8 ? 2 : 1;
  return (
    <figure className="chart" aria-labelledby={`${id}-t`}>
      <figcaption>
        <span id={`${id}-t`} className="chart-title">{title}</span>
        <button type="button" className="link" onClick={() => setTable(t => !t)} aria-expanded={table}>
          {table ? "Show chart" : "Show table"}
        </button>
      </figcaption>
      {kinds.length > 1 && <ul className="legend" aria-label="Legend">
        {kinds.map(k => <li key={k}><i style={{background: COLORS[k]}} />{LABELS[k]}</li>)}
      </ul>}
      {table ? (
        <table className="data-table">
          <thead><tr><th scope="col">Snapshot</th>{kinds.map(k => <th scope="col" key={k}>{LABELS[k]}</th>)}{kinds.length > 1 && <th scope="col">Total</th>}</tr></thead>
          <tbody>{dates.map((d, i) => <tr key={d}><th scope="row">{d}</th>{kinds.map(k => <td key={k}>{series[k][i]}</td>)}{kinds.length > 1 && <td>{totals[i]}</td>}</tr>)}</tbody>
        </table>
      ) : (
        <div className="chart-plot">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}. ${dates.length} snapshots from ${dates[0]} to ${dates[dates.length - 1]}; latest total ${totals[totals.length - 1]}.`}>
            {ticks.map(t => <g key={t}>
              <line x1={left} x2={W - right} y1={y(t)} y2={y(t)} className={t === 0 ? "axis" : "grid"} />
              <text x={left - 6} y={y(t) + 3.5} className="tick" textAnchor="end">{t}</text>
            </g>)}
            {dates.map((d, i) => {
              const cx = left + slot * i + slot / 2;
              let acc = 0;
              return <g key={d}>
                {kinds.map((k, j) => {
                  const v = series[k][i];
                  const y0 = y(acc), y1 = y(acc + v);
                  acc += v;
                  const isTop = j === kinds.length - 1 || kinds.slice(j + 1).every(kk => series[kk][i] === 0);
                  const gap = j > 0 && v > 0 ? 1 : 0; // 2px surface gap between stacked fills (1px each side)
                  const h = Math.max(0, y0 - y1 - gap);
                  return isTop
                    ? <path key={k} d={topRounded(cx - bar / 2, y1, bar, h)} fill={COLORS[k]} opacity={active === i ? 1 : 0.72} />
                    : <rect key={k} x={cx - bar / 2} y={y1 + 1} width={bar} height={Math.max(0, h - 1)} fill={COLORS[k]} opacity={active === i ? 1 : 0.72} />;
                })}
                {totals[i] === 0 && <line x1={cx - bar / 2} x2={cx + bar / 2} y1={y(0) - 1} y2={y(0) - 1} className="zero" />}
                {i % labelEvery === (dates.length - 1) % labelEvery &&
                  <text x={cx} y={H - 6} className="tick" textAnchor="middle">{shortDate(d).replace(/^20/, "’")}</text>}
              </g>;
            })}
            <text x={left + slot * (dates.length - 0.5)} y={y(totals[totals.length - 1]) - 4} className="direct" textAnchor="middle">{totals[totals.length - 1]}</text>
          </svg>
          <div className="hits">{dates.map((d, i) => <button key={d} type="button"
            style={{left: `${((left + slot * i) / W) * 100}%`, width: `${(slot / W) * 100}%`, top: `${(top / H) * 100}%`, height: `${(plotH / H) * 100}%`}}
            aria-label={`${d}: ${kinds.map(k => `${series[k][i]} ${LABELS[k].toLowerCase()}`).join(", ")}. Show this snapshot.`}
            aria-current={highlight === i ? "true" : undefined}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(i)} onBlur={() => setHover(null)} onClick={() => onPick(i)} />)}</div>
          {hover !== null && <div className="tooltip" aria-hidden style={{left: `${((left + slot * hover + slot / 2) / W) * 100}%`}}>
            <strong>{dates[hover]}</strong>
            {kinds.map(k => <span key={k}><i style={{background: COLORS[k]}} />{LABELS[k]} {series[k][hover]}</span>)}
            {kinds.length > 1 && <span>Total {totals[hover]}</span>}
          </div>}
        </div>
      )}
      {caption && <p className="chart-caption">{caption}</p>}
    </figure>
  );
}
