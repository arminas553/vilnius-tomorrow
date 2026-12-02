"""Presentation figures (SVG) generated only from exported project outputs.

  presentation/figures/01_coverage.svg       mapped venues per OSM snapshot vs active register premises
  presentation/figures/02_change_map.svg     change in mapped venues per 500 m square, first full year -> latest
  presentation/figures/03_survivorship.svg   why the forecasting gate failed (record vs building survival)
  presentation/figures/04_hook_<district>.svg the narrative neighbourhood: its mapped venues per snapshot
  presentation/figures/05_backtest.svg       retrospective test: every model vs baselines on the same held-out year
  presentation/figures/06_uncertainty.svg    bootstrap range of the MAE improvement vs the release bar; interval coverage
  presentation/figures/facts.json           every number quoted in presentation/DEMO.md
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web/public/data"
OUT = ROOT / "presentation/figures"
INK, INK2, INK3, SURF, GRID = "#eef2f1", "#a9b6b8", "#7f8d90", "#16222a", "#2b3a42"
CAFE, REST, REG = "#e76624", "#00a888", "#f2f5f4"
CHANGE = [(-5, "#6aabf1"), (-2, "#3f78b8"), (-1, "#2b4f73"), (0, "#4a5960"), (1, "#7a4a33"), (4, "#c0622f"), (math.inf, "#f08a4b")]
FONT = 'font-family="DM Sans, system-ui, -apple-system, Segoe UI, sans-serif"'


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" {FONT}>'
            f'<title>{title}</title><rect width="{w}" height="{h}" fill="{SURF}"/>{body}</svg>\n')


def text(x, y, s, size=14, fill=INK, anchor="start", weight=400):
    s = str(s).replace("&", "&amp;").replace("<", "&lt;")
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>'


def nice(v):
    step = 10 ** math.floor(math.log10(max(v, 1)))
    for m in (1, 2, 2.5, 5, 10):
        if m * step >= v:
            return m * step
    return 10 * step


def label(date):
    return date[:4] if date.endswith("-01-01") else {"12": "Dec"}.get(date[5:7], date[5:7]) + " " + date[:4]


def coverage(ins, reg):
    W, H, L, R, T, B = 1200, 620, 80, 40, 110, 80
    dates = ins["dates"]
    tot = [c + r for c, r in zip(ins["city"]["cafe"], ins["city"]["restaurant"])]
    ymax = nice(max(max(tot), max(reg["eligible"])) * 1.08)
    pw, ph = W - L - R, H - T - B
    # time axis by actual date
    t0 = 2014.0
    t1 = 2027.0
    def X(d):
        y, m, dd = int(d[:4]), int(d[5:7]), int(d[8:10])
        return L + (y + (m - 1) / 12 + (dd - 1) / 365 - t0) / (t1 - t0) * pw
    Y = lambda v: T + ph - v / ymax * ph  # noqa: E731
    b = [text(L, 44, "Cafés and restaurants: what the map shows vs what the register lists", 24, weight=600),
         text(L, 74, "Columns: venues mapped in OpenStreetMap on 1 January each year (+ 1 Dec 2026). Diamonds: café/restaurant premises active in the VMVT register.", 14, INK2)]
    for i in range(5):
        v = ymax * i / 4
        b.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID if i else "#4a5960"}"/>')
        b.append(text(L - 10, Y(v) + 5, f"{v:,.0f}", 12, INK3, "end"))
    bw = pw / 13 * 0.55
    for i, d in enumerate(dates):
        x = X(d)
        c, r = ins["city"]["cafe"][i], ins["city"]["restaurant"][i]
        b.append(f'<rect x="{x - bw / 2:.1f}" y="{Y(c):.1f}" width="{bw:.1f}" height="{Y(0) - Y(c):.1f}" fill="{CAFE}"/>')
        b.append(f'<rect x="{x - bw / 2:.1f}" y="{Y(c + r):.1f}" width="{bw:.1f}" height="{Y(c) - Y(c + r) - 2:.1f}" fill="{REST}" rx="2"/>')
        b.append(text(x, H - B + 22, d[:4] if d.endswith("-01-01") else label(d), 12, INK3, "middle"))
    for lab_i in (0, len(dates) - 1):
        b.append(text(X(dates[lab_i]), Y(tot[lab_i]) - 8, f"{tot[lab_i]:,}", 13, INK, "middle", 600))
    for d, n in zip(reg["dates"], reg["eligible"]):
        x, y = X(d), Y(n)
        b.append(f'<path d="M{x:.1f},{y - 9:.1f} L{x + 9:.1f},{y:.1f} L{x:.1f},{y + 9:.1f} L{x - 9:.1f},{y:.1f} Z" fill="{REG}" stroke="{SURF}" stroke-width="2"/>')
        b.append(text(x + (14 if d < "2020" else -14), y + 5, f"{n:,} registered ({d[:7]})", 13, INK, "start" if d < "2020" else "end", 600))
    lx = L
    for col, name in ((CAFE, "Cafés (OSM)"), (REST, "Restaurants (OSM)"), (REG, "Active café/restaurant premises in the VMVT register")):
        b.append(f'<rect x="{lx}" y="{H - 34}" width="12" height="12" fill="{col}"/>')
        b.append(text(lx + 18, H - 24, name, 12.5, INK2))
        lx += 18 + len(name) * 7 + 28
    return svg(W, H, "".join(b), "Mapped venues per OSM snapshot and active register premises")


def change_map(ins, grid, districts, base):
    W, H = 1200, 900
    feats = grid["features"]
    lons = [p[0] for f in districts["features"] for poly in (f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]]) for ring in poly for p in ring]
    lats = [p[1] for f in districts["features"] for poly in (f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]]) for ring in poly for p in ring]
    k = math.cos(math.radians(54.69))
    x0, x1, y0, y1 = min(lons), max(lons), min(lats), max(lats)
    s = min((W - 360) / ((x1 - x0) * k), (H - 140) / (y1 - y0))
    P = lambda lon, lat: (40 + (lon - x0) * k * s, 110 + (y1 - lat) * s)  # noqa: E731

    def path(geom):
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        return "".join("M" + "L".join(f"{P(*p)[0]:.1f},{P(*p)[1]:.1f}" for p in ring) + "Z" for poly in polys for ring in poly)

    i0, i1 = ins["dates"].index(base), len(ins["dates"]) - 1
    b = [text(40, 44, f"Where Vilnius gained mapped cafés and restaurants, {base[:4]} → {label(ins['dates'][i1])}", 24, weight=600),
         text(40, 74, "Change in OpenStreetMap-mapped venues per 500 m square (official city boundary, LKS-94 grid). Observed map change, not a forecast.", 14, INK2)]
    b += [f'<path d="{path(f["geometry"])}" fill="#27353e"/>' for f in districts["features"]]
    for f in feats:
        c = ins["cells"].get(f["properties"]["id"])
        if not c:
            continue
        a = c["cafe"][i0] + c["restaurant"][i0]
        z = c["cafe"][i1] + c["restaurant"][i1]
        if a == 0 and z == 0:
            continue
        col = next(col for lim, col in CHANGE if z - a <= lim)
        b.append(f'<path d="{path(f["geometry"])}" fill="{col}"/>')
    b += [f'<path d="{path(f["geometry"])}" fill="none" stroke="#a8b7b7" stroke-opacity="0.5" stroke-dasharray="4 4" stroke-width="0.8"/>' for f in districts["features"]]
    # Greedy label declutter: busiest elderships first; skip a label that would overlap one already placed.
    placed = []
    busy = lambda f: -sum(ins["districts"].get(f["properties"]["id"], {}).get(k, [0])[-1] for k in ("cafe", "restaurant"))  # noqa: E731
    for f in sorted(districts["features"], key=busy):
        cx, cy = P(*f["properties"]["center"])
        name = f["properties"]["name"].upper()
        w = len(name) * 7.2
        for dx, dy in ((0, 0), (0, 16), (0, -16), (-w / 3, 16), (w / 3, -16)):
            box = (cx + dx - w / 2 - 3, cy + dy - 12, cx + dx + w / 2 + 3, cy + dy + 4)
            if not any(box[0] < q[2] and q[0] < box[2] and box[1] < q[3] and q[1] < box[3] for q in placed):
                break
        else:
            continue
        cx, cy = cx + dx, cy + dy
        placed.append(box)
        b.append(f'<text x="{cx:.1f}" y="{cy:.1f}" font-size="10.5" fill="{INK}" text-anchor="middle" font-weight="600" '
                 f'stroke="{SURF}" stroke-width="3" paint-order="stroke">{name}</text>')
    lx, ly = W - 290, 160
    b.append(text(lx, ly - 20, "Change in mapped venues", 14, INK, weight=600))
    labels = ["−5 or less", "−4 to −2", "−1", "no change", "+1", "+2 to +4", "+5 or more"]
    for j, ((_, col), lab) in enumerate(zip(CHANGE[::-1], labels[::-1])):
        b.append(f'<rect x="{lx}" y="{ly + j * 26}" width="18" height="16" fill="{col}" rx="2"/>')
        b.append(text(lx + 28, ly + j * 26 + 13, lab, 13, INK2))
    top = ins["hotspots"][base]["cells"][:5]
    b.append(text(lx, ly + 230, "Biggest gains (≥5 venues at end)", 14, INK, weight=600))
    names = {f["properties"]["id"]: f["properties"]["name"] for f in districts["features"]}
    for j, h in enumerate(top):
        b.append(text(lx, ly + 256 + j * 22, f"{j + 1}. {names.get(h['district'], '?')}: {h['from']} → {h['to']} (+{h['gain']})", 13, INK2))
    b.append(text(40, H - 20, "© OpenStreetMap contributors (ODbL); boundaries © Registrų centras (CC BY 4.0)", 11.5, INK3))
    return svg(W, H, "".join(b), "Change map")


def survivorship(audit):
    s = audit["evidence"]["survivorship"]["by_certificate_year"]
    years = list(s)
    W, H, L, R, T, B = 1200, 560, 80, 40, 120, 70
    pw, ph = W - L - R, H - T - B
    Y = lambda v: T + ph - v * ph  # noqa: E731
    o = audit["evidence"]["survivorship"]
    b = [text(L, 44, "Why there is no forecast: register records do not survive", 24, weight=600),
         text(L, 74, f"Café/restaurant registrations listed in the ~May 2018 VMVT snapshot, by certificate year. Only {o['overall_record_survival']:.0%} are still listed with the same address and date in Dec 2026,", 14, INK2),
         text(L, 94, f"although {o['overall_address_survival']:.0%} of the same buildings still host a listed café or restaurant: premises persist, records are replaced.", 14, INK2)]
    for i in range(5):
        v = i / 4
        b.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID if i else "#4a5960"}"/>')
        b.append(text(L - 10, Y(v) + 5, f"{v:.0%}", 12, INK3, "end"))
    slot = pw / len(years)
    bw = slot * 0.32
    for i, y in enumerate(years):
        cx = L + slot * (i + 0.5)
        for j, (key, col) in enumerate((("address_share", "#5d7f8c"), ("record_share", "#e8b04a"))):
            v = s[y][key]
            x = cx - bw - 1 + j * (bw + 2)
            b.append(f'<rect x="{x:.1f}" y="{Y(v):.1f}" width="{bw:.1f}" height="{Y(0) - Y(v):.1f}" fill="{col}" rx="2"/>')
        b.append(text(cx, H - B + 22, y, 12, INK3, "middle"))
        b.append(text(cx, H - B + 38, f"n={s[y]['in_2018_snapshot']}", 10.5, INK3, "middle"))
    for j, (col, name) in enumerate((("#5d7f8c", "Building still hosts a listed café/restaurant"), ("#e8b04a", "Same registration record still listed"))):
        b.append(f'<rect x="{L + j * 380}" y="{H - 22}" width="12" height="12" fill="{col}"/>')
        b.append(text(L + j * 380 + 18, H - 12, name, 12.5, INK2))
    return svg(W, H, "".join(b), "Survivorship of register records")


def hook(ins, reg, district_id, name):
    W, H, L, R, T, B = 1200, 560, 80, 40, 110, 70
    s = ins["districts"][district_id]
    dates = ins["dates"]
    tot = [c + r for c, r in zip(s["cafe"], s["restaurant"])]
    ymax = nice(max(tot) * 1.1)
    pw, ph = W - L - R, H - T - B
    Y = lambda v: T + ph - v / ymax * ph  # noqa: E731
    slot = pw / len(dates)
    bw = slot * 0.55
    b = [text(L, 44, f"{name}: mapped cafés and restaurants, {label(dates[0])} → {label(dates[-1])}", 24, weight=600),
         text(L, 74, f"OpenStreetMap snapshots ({tot[0]} → {tot[-1]}). The register listed {reg['districts'].get(district_id, [0, 0, 0])[-1]} active café/restaurant premises here on {reg['dates'][-1]} (geocoded).", 14, INK2)]
    for i in range(5):
        v = ymax * i / 4
        b.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID if i else "#4a5960"}"/>')
        b.append(text(L - 10, Y(v) + 5, f"{v:,.0f}", 12, INK3, "end"))
    for i, d in enumerate(dates):
        x = L + slot * (i + 0.5)
        c, r = s["cafe"][i], s["restaurant"][i]
        b.append(f'<rect x="{x - bw / 2:.1f}" y="{Y(c):.1f}" width="{bw:.1f}" height="{Y(0) - Y(c):.1f}" fill="{CAFE}"/>')
        b.append(f'<rect x="{x - bw / 2:.1f}" y="{Y(c + r):.1f}" width="{bw:.1f}" height="{max(0, Y(c) - Y(c + r) - 2):.1f}" fill="{REST}" rx="2"/>')
        b.append(text(x, H - B + 22, label(d) if not d.endswith("-01-01") else d[:4], 12, INK3, "middle"))
    b.append(text(L + slot * (len(dates) - 0.5), Y(tot[-1]) - 8, tot[-1], 13, INK, "middle", 600))
    b.append(text(L + slot * 0.5, Y(tot[0]) - 8, tot[0], 13, INK, "middle", 600))
    for j, (col, nm) in enumerate(((CAFE, "Cafés"), (REST, "Restaurants"))):
        b.append(f'<rect x="{L + j * 140}" y="{H - 22}" width="12" height="12" fill="{col}"/>')
        b.append(text(L + j * 140 + 18, H - 12, nm, 12.5, INK2))
    return svg(W, H, "".join(b), f"{name} history")


NAMES = {"last_12_months": "Repeat last 12 months", "five_year_rate": "5-year average rate",
         "cell_training_mean": "Square's long-run mean", "poisson_glm": "Poisson regression",
         "catboost_poisson": "CatBoost (Poisson)", "lightgbm_poisson": "LightGBM (Poisson)"}
BASE_COL, ML_COL = "#5d7f8c", "#e8b04a"


def backtest(ev):
    T = ev["test"]
    m = T["metrics"]
    order = sorted(m, key=lambda k: (k in ("poisson_glm", "catboost_poisson", "lightgbm_poisson"), m[k]["mae"]))
    W, H, T0 = 1200, 150 + 46 * len(order) + 90, 150
    L, gap, pw = 260, 80, 380
    b = [text(40, 44, "Retrospective test: could past licences anticipate the next 12 months?", 24, weight=600),
         text(40, 74, f"Held-out year {ev['test_origin'][:7]} to 2019-01; {T['events']} new licensed café/restaurant premises across {T['rows']:,} squares "
              f"({ev['resolution']['chosen']} m). Same rows for every method.", 14, INK2),
         text(40, 94, "History only: the licence data end in 2019, so no model here forecasts today.", 14, INK2)]
    panels = (("mae", "Mean absolute error per square (lower is better)", lambda v: f"{v:.4f}"),
              ("hits", f"Squares with an event found in the top {m[order[0]]['k']} (higher is better)", lambda v: f"{v:.0f}"))
    for p_i, (key, title, fmt) in enumerate(panels):
        x0 = L + p_i * (pw + gap + 40)
        vals = {k: (m[k]["mae"] if key == "mae" else m[k]["precision_at_k"] * m[k]["k"]) for k in order}
        vmax = max(vals.values()) * 1.15 or 1
        b.append(text(x0, T0 - 12, title, 13, INK, weight=600))
        b.append(f'<line x1="{x0}" x2="{x0}" y1="{T0}" y2="{T0 + 46 * len(order) - 10}" stroke="#4a5960"/>')
        for j, k in enumerate(order):
            y = T0 + j * 46
            w = vals[k] / vmax * pw
            col = BASE_COL if k in ("last_12_months", "five_year_rate", "cell_training_mean") else ML_COL
            b.append(f'<path d="M{x0},{y + 6} h{max(w - 4, 0):.1f} a4,4 0 0 1 4,4 v18 a4,4 0 0 1 -4,4 h-{max(w - 4, 0):.1f} Z" fill="{col}"/>')
            b.append(text(x0 + w + 8, y + 22, fmt(vals[k]), 13, INK, weight=600 if k in (ev["selected_on_validation"]["model"], ev["selected_on_validation"]["best_baseline"]) else 400))
            if p_i == 0:
                b.append(text(L - 14, y + 22, NAMES.get(k, k), 13.5, INK, "end"))
    rel, boot = T["relative_mae_improvement"], T["bootstrap"]
    sel = NAMES[ev["selected_on_validation"]["model"]]
    yb = T0 + 46 * len(order) + 20
    b.append(text(40, yb, f"{sel} vs the baseline chosen on validation ({NAMES[ev['selected_on_validation']['best_baseline']].lower()}): {rel:+.1%} MAE improvement (spatial block bootstrap 90% range {boot['rel_improvement_p05']:+.1%} to "
                  f"{boot['rel_improvement_p95']:+.1%}).", 13, INK2))
    b.append(text(40, yb + 20, "Pre-declared bar: ≥5% better, with the bootstrap 5th percentile above zero — "
                  f"{'met' if ev['decision']['retrospective_model_passes_heuristic'] else 'not met'}.", 13, INK2))
    for j, (col, nm) in enumerate(((BASE_COL, "Simple baseline"), (ML_COL, "Statistical / ML model"))):
        b.append(f'<rect x="{40 + j * 200}" y="{H - 30}" width="12" height="12" fill="{col}"/>')
        b.append(text(40 + j * 200 + 18, H - 20, nm, 12.5, INK2))
    return svg(W, H, "".join(b), "Retrospective model test against baselines")


def uncertainty(ev):
    """Error and uncertainty: bootstrap range of the MAE improvement vs the release bar, and interval coverage."""
    T, m = ev["test"], ev["test"]["metrics"]
    boot, rel = T["bootstrap"], T["relative_mae_improvement"]
    sel, base = ev["selected_on_validation"]["model"], ev["selected_on_validation"]["best_baseline"]
    order = sorted(m, key=lambda k: (k in ("poisson_glm", "catboost_poisson", "lightgbm_poisson"), m[k]["mae"]))
    W, L, R = 1200, 300, 1120
    b = [text(40, 44, "How sure can we be? Error and uncertainty in the retrospective test", 24, weight=600),
         text(40, 74, f"Held-out year {ev['test_origin'][:7]} to 2019-01, {T['rows']:,} squares of {ev['resolution']['chosen']} m. "
              "History only: nothing here forecasts today.", 14, INK2)]
    # Panel A: bootstrap range of the relative MAE improvement
    yA = 140
    lo_v = min(-0.10, math.floor(boot["rel_improvement_p05"] * 20) / 20)
    hi_v = max(0.10, math.ceil(boot["rel_improvement_p95"] * 20) / 20)
    X = lambda v: L + (v - lo_v) / (hi_v - lo_v) * (R - L)  # noqa: E731
    b.append(text(40, yA - 16, f"1. MAE improvement of {NAMES[sel]} over the {NAMES[base].lower()} (spatial block bootstrap, "
                  f"{boot['resamples']:,} resamples of 2 km blocks)", 14, weight=600))
    yr = yA + 30
    for v in [lo_v + i * 0.05 for i in range(int(round((hi_v - lo_v) / 0.05)) + 1)]:
        b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{yr - 22}" y2="{yr + 22}" stroke="{GRID}"/>')
        b.append(text(X(v), yr + 40, f"{v:+.0%}" if abs(v) > 1e-9 else "0%", 12, INK3, "middle"))
    b.append(f'<line x1="{X(0):.1f}" x2="{X(0):.1f}" y1="{yr - 26}" y2="{yr + 24}" stroke="{INK2}" stroke-width="1.5"/>')
    b.append(f'<line x1="{X(0.05):.1f}" x2="{X(0.05):.1f}" y1="{yr - 26}" y2="{yr + 24}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    b.append(text(X(0.05) + 6, yr - 14, "release bar: +5%", 12, INK))
    x1, x2 = X(boot["rel_improvement_p05"]), X(boot["rel_improvement_p95"])
    b.append(f'<rect x="{x1:.1f}" y="{yr - 9}" width="{x2 - x1:.1f}" height="18" rx="4" fill="{ML_COL}" fill-opacity="0.45"/>')
    b.append(f'<line x1="{X(boot["rel_improvement_p50"]):.1f}" x2="{X(boot["rel_improvement_p50"]):.1f}" y1="{yr - 9}" y2="{yr + 9}" stroke="{ML_COL}" stroke-width="2"/>')
    b.append(f'<circle cx="{X(rel):.1f}" cy="{yr}" r="6" fill="{ML_COL}" stroke="{SURF}" stroke-width="2"/>')
    b.append(text(L - 14, yr + 5, "Observed and 90% range", 13.5, INK, "end"))
    b.append(text(L, yr + 62, "← simple baseline better", 12, INK3))
    b.append(text(R, yr + 62, "model better →", 12, INK3, "end"))
    b.append(text(40, yr + 88, f"Observed {rel:+.1%} (dot); 90% range {boot['rel_improvement_p05']:+.1%} to {boot['rel_improvement_p95']:+.1%} (band; tick = median "
                  f"{boot['rel_improvement_p50']:+.1%}). The model had the lower error in {boot['share_better']:.0%} of resamples: no better than a coin flip.", 13, INK2))
    # Panel B: 90% interval coverage among squares that had events
    yB = yr + 150
    b.append(text(40, yB - 16, f"2. Do the 90% Poisson intervals hold where it matters? Coverage among the {T['cells_with_events']} squares that had a new premises",
                  14, weight=600))
    pw = R - L
    for j, k in enumerate(order):
        y = yB + 10 + j * 40
        v = m[k]["coverage90_event_cells"] or 0
        w = v * pw
        col = BASE_COL if k in ("last_12_months", "five_year_rate", "cell_training_mean") else ML_COL
        b.append(f'<path d="M{L},{y} h{max(w - 4, 0):.1f} a4,4 0 0 1 4,4 v18 a4,4 0 0 1 -4,4 h-{max(w - 4, 0):.1f} Z" fill="{col}"/>')
        b.append(text(L + w + 8, y + 16, f"{v:.0%}", 13, INK, weight=600 if k in (sel, base) else 400))
        b.append(text(L - 14, y + 16, NAMES.get(k, k), 13.5, INK, "end"))
    yN = yB + 10 + 40 * len(order)
    b.append(f'<line x1="{L + 0.9 * pw:.1f}" x2="{L + 0.9 * pw:.1f}" y1="{yB}" y2="{yN}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    b.append(text(L + 0.9 * pw, yN + 18, "nominal 90%", 12, INK, "middle"))
    b.append(f'<line x1="{L}" x2="{L}" y1="{yB}" y2="{yN - 8}" stroke="#4a5960"/>')
    b.append(text(40, yN + 46, f"Every method's intervals miss too many of the squares that actually changed. Over all {T['rows']:,} squares coverage looks near 99% "
                  "only because most squares stay empty.", 13, INK2))
    b.append(text(40, yN + 66, "A real forecast would need wider, empirically calibrated intervals (e.g. conformal) — another reason none is published.", 13, INK2))
    H = yN + 120
    for j, (col, nm) in enumerate(((BASE_COL, "Simple baseline"), (ML_COL, "Statistical / ML model"))):
        b.append(f'<rect x="{40 + j * 200}" y="{H - 30}" width="12" height="12" fill="{col}"/>')
        b.append(text(40 + j * 200 + 18, H - 20, nm, 12.5, INK2))
    return svg(W, H, "".join(b), "Error and uncertainty in the retrospective test")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ins = json.loads((WEB / "insights.json").read_text())
    reg = json.loads((WEB / "register.json").read_text())
    grid = json.loads((WEB / "grid.geojson").read_text())
    districts = json.loads((WEB / "districts.geojson").read_text())
    audit = json.loads((ROOT / "reports/data_audit.json").read_text())
    base = "2016-01-01" if "2016-01-01" in ins["dates"] else ins["dates"][0]
    i0, i1 = ins["dates"].index(base), len(ins["dates"]) - 1
    names = {f["properties"]["id"]: f["properties"]["name"] for f in districts["features"]}
    # Narrative hook: the eldership with the largest absolute gain in mapped venues since the base year
    # (excluding the Old Town, which leads on stock and is the obvious, less surprising story).
    gains = {d: (s["cafe"][i1] + s["restaurant"][i1]) - (s["cafe"][i0] + s["restaurant"][i0])
             for d, s in ins["districts"].items() if d in names}
    ranked = sorted(gains, key=lambda d: -gains[d])
    hook_id = next(d for d in ranked if names[d] != "Senamiestis")
    (OUT / "01_coverage.svg").write_text(coverage(ins, reg))
    (OUT / "02_change_map.svg").write_text(change_map(ins, grid, districts, base))
    (OUT / "03_survivorship.svg").write_text(survivorship(audit))
    slug = names[hook_id].lower().replace("ž", "z").replace("ė", "e").replace("š", "s").replace("ū", "u").replace("į", "i").replace("č", "c").replace(" ", "-")
    (OUT / f"04_hook_{slug}.svg").write_text(hook(ins, reg, hook_id, names[hook_id]))
    tot = lambda s, i: s["cafe"][i] + s["restaurant"][i]  # noqa: E731
    facts = {
        "snapshots": ins["dates"], "base": base, "latest": ins["dates"][-1],
        "city_total": {d: tot(ins["city"], i) for i, d in enumerate(ins["dates"])},
        "city_cafe_latest": ins["city"]["cafe"][-1], "city_restaurant_latest": ins["city"]["restaurant"][-1],
        "district_gain_since_base": {names[d]: gains[d] for d in ranked},
        "district_latest": {names[d]: tot(s, -1) for d, s in ins["districts"].items() if d in names},
        "hook": {"id": hook_id, "name": names[hook_id], "series": [tot(ins["districts"][hook_id], i) for i in range(len(ins["dates"]))],
                 "register": reg["districts"].get(hook_id), "top_cells": [h for h in ins["hotspots"][base]["cells"] if h["district"] == hook_id]},
        "hotspots_since_base": ins["hotspots"][base]["cells"],
        "turnover_last": ins["turnover"][-2], "turnover_latest": ins["turnover"][-1],
        "register": {"dates": reg["dates"], "eligible": reg["eligible"], "geocoded": reg["city"], "geocode_rate": reg["geocode_rate"]},
        "osm_vs_register_latest": {"osm": tot(ins["city"], -1), "register_eligible": reg["eligible"][-1]},
        "gate": audit["decision"]["gate"], "survival": {k: audit["evidence"]["survivorship"][k] for k in ("overall_record_survival", "overall_address_survival")},
        "audit_geocode_rate_current": audit["evidence"]["mtsr"]["geocode_rate"],
    }
    ev_path = ROOT / "reports/model_evaluation.json"
    if ev_path.exists():
        ev = json.loads(ev_path.read_text())
        (OUT / "05_backtest.svg").write_text(backtest(ev))
        (OUT / "06_uncertainty.svg").write_text(uncertainty(ev))
        T = ev["test"]
        facts["retrospective_model"] = {
            "test_origin": ev["test_origin"], "events": T["events"], "rows": T["rows"], "resolution_m": ev["resolution"]["chosen"],
            "selected": ev["selected_on_validation"], "mae": {k: v["mae"] for k, v in T["metrics"].items()},
            "precision_at_k": {k: v["precision_at_k"] for k, v in T["metrics"].items()},
            "coverage90_event_cells": {k: v["coverage90_event_cells"] for k, v in T["metrics"].items()}, "cells_with_events": T["cells_with_events"], "k":next(iter(T["metrics"].values()))["k"],
            "relative_mae_improvement": T["relative_mae_improvement"], "bootstrap": T["bootstrap"],
            "passes_heuristic": ev["decision"]["retrospective_model_passes_heuristic"], "forecast_released": False}
    (OUT / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: facts[k] for k in ("hook", "osm_vs_register_latest", "city_total")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
