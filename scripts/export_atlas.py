"""Join dated OSM snapshots to the fixed geographic frame and publish aggregate insights.

Outputs
  web/public/data/atlas.json        per-snapshot mapped venues (OSM id, category, position, district, cell)
  web/public/data/insights.json     precomputed city/district/cell series, map turnover and hotspot lists
  data/processed/snapshot_coverage.json, data/osm_manifest.json   evidence + provenance

Every number here describes what OpenStreetMap contributors had mapped on a date.
It is not a register of openings, registrations or closures (see DECISIONS.md).
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from shapely import Point, STRtree
from shapely.geometry import shape

from snapshots import CACHE, EDITIONS, RAW, ROOT, digest, write_json

PUBLIC = ROOT / "web/public/data"
KINDS = ("cafe", "restaurant")
MATCH_METRES = 25          # redraw tolerance when linking venues across snapshots
HOTSPOT_MIN_LATEST = 5     # minimum support: cell needs >=5 mapped venues at the later date
HOTSPOT_TOP = 10


def read(path: Path):
    return json.loads(path.read_text())


class Locator:
    def __init__(self, path: Path):
        features = read(path)["features"]
        self.ids = [f["properties"]["id"] for f in features]
        self.tree = STRtree([shape(f["geometry"]) for f in features])

    def locate(self, point):
        # Lexical tie-breaking gives a single reproducible owner to a shared edge.
        ids = [self.ids[i] for i in self.tree.query(point, predicate="intersects")]
        return min(ids) if ids else None


def metres(a, b):
    """Equirectangular distance; adequate at the 25 m scale used for matching."""
    lat = math.radians((a[1] + b[1]) / 2)
    dx = (a[0] - b[0]) * 111_320 * math.cos(lat)
    dy = (a[1] - b[1]) * 110_574
    return math.hypot(dx, dy)


def turnover(prev, cur):
    """Classify venues between two snapshots.

    A current venue *continues* if the same OSM object existed before, or (to absorb
    node->building redraws and re-created objects) an unmatched earlier venue lies
    within MATCH_METRES. Category changes count as continuing. Greedy nearest match,
    deterministic order.
    """
    prev_by_id = {r[0]: r for r in prev}
    cur_by_id = {r[0]: r for r in cur}
    same = set(prev_by_id) & set(cur_by_id)
    left_prev = [r for r in prev if r[0] not in same]
    left_cur = [r for r in cur if r[0] not in same]
    used, redrawn = set(), 0
    for r in sorted(left_cur, key=lambda r: r[0]):
        best, dist = None, MATCH_METRES
        for p in left_prev:
            if p[0] in used:
                continue
            d = metres((r[2], r[3]), (p[2], p[3]))
            if d <= dist:
                best, dist = p, d
        if best is not None:
            used.add(best[0])
            redrawn += 1
    continuing = len(same) + redrawn
    return {"continuing": continuing, "same_object": len(same), "matched_by_position": redrawn,
            "added": len(cur) - continuing, "removed": len(prev) - continuing}


def hotspots(cells, dates, base, latest):
    """Cells ranked by absolute gain in mapped venues between two snapshot indices."""
    out = []
    for cell, series in cells.items():
        a = series["cafe"][base] + series["restaurant"][base]
        b = series["cafe"][latest] + series["restaurant"][latest]
        if b >= HOTSPOT_MIN_LATEST and b - a > 0:
            out.append({"cell": cell, "district": series["district"], "from": a, "to": b, "gain": b - a})
    out.sort(key=lambda h: (-h["gain"], -h["to"], h["cell"]))
    return {"from": dates[base], "to": dates[latest], "cells": out[:HOTSPOT_TOP],
            "eligible": len(out)}


def latest_names(edition):
    """Business names for the kept latest PBF (OSM name tag only; no personal fields)."""
    cache = CACHE / f"{edition}.names.json"
    if cache.exists():
        return read(cache)
    pbf = RAW / f"lithuania-{edition}.osm.pbf"
    if not pbf.exists():
        return {}
    import osmium as osm
    names = {}
    for obj in osm.FileProcessor(pbf).with_filter(osm.filter.KeyFilter("amenity")):
        if obj.tags.get("amenity") in KINDS and "name" in obj.tags and (obj.is_node() or obj.is_way()):
            names[("n" if obj.is_node() else "w") + str(obj.id)] = obj.tags["name"]
    write_json(cache, names)
    return names


def build():
    cells_loc = Locator(PUBLIC / "grid.geojson")
    districts_loc = Locator(PUBLIC / "districts.geojson")
    grid_ids = sorted(cells_loc.ids)
    snapshots, evidence, sources = [], [], []
    for edition in EDITIONS:
        raw = read(CACHE / f"{edition}.json")
        source = read(CACHE / f"{edition}.source.json")
        if digest(CACHE / f"{edition}.json") != source["extract_sha256"]:
            raise ValueError(f"Unverified snapshot {edition}")
        matched, seen = [], set()
        for osm_id, kind, x, y in raw["rows"]:
            if osm_id in seen:
                raise ValueError(f"Duplicate {osm_id} in {edition}")
            seen.add(osm_id)
            pt = Point(x, y)
            cell = cells_loc.locate(pt)
            if cell:
                matched.append([osm_id, kind, x, y, districts_loc.locate(pt), cell])
        snapshots.append({"date": raw["date"], "edition": edition, "rows": matched})
        cats = Counter(r[1] for r in matched)
        evidence.append({"date": raw["date"], "edition": edition, "bbox_records": len(seen),
                         "city_records": len(matched), "outside_municipality": len(seen) - len(matched),
                         "without_district": sum(r[4] is None for r in matched),
                         "categories": {k: cats[k] for k in KINDS}, "duplicates": 0,
                         "occupied_cells": len({r[5] for r in matched})})
        sources.append(source)
    dates = [s["date"] for s in snapshots]
    if dates != sorted(dates) or len(set(dates)) != len(dates):
        raise ValueError("Invalid snapshot order")

    # Cell and district series (zero-filled: every cell is observed in every snapshot).
    n = len(snapshots)
    # A cell's label is the eldership containing its representative point (static geography).
    district_of = {f["properties"]["id"]: districts_loc.locate(shape(f["geometry"]).representative_point())
                   for f in read(PUBLIC / "grid.geojson")["features"]}
    cells = {}
    for cid in grid_ids:
        cells[cid] = {"district": district_of.get(cid), "cafe": [0] * n, "restaurant": [0] * n}
    districts = defaultdict(lambda: {"cafe": [0] * n, "restaurant": [0] * n})
    for i, s in enumerate(snapshots):
        for r in s["rows"]:
            cells[r[5]][r[1]][i] += 1
            districts[r[4] or "unassigned"][r[1]][i] += 1
    city = {k: [sum(1 for r in s["rows"] if r[1] == k) for s in snapshots] for k in KINDS}
    churn = [None] + [dict(turnover(snapshots[i - 1]["rows"], snapshots[i]["rows"]),
                           **{"from": dates[i - 1], "to": dates[i]}) for i in range(1, n)]
    latest = n - 1
    hot = {dates[b]: hotspots(cells, dates, b, latest) for b in range(latest)}

    names = latest_names(EDITIONS[-1])
    present_names = {r[0]: names[r[0]] for r in snapshots[-1]["rows"] if r[0] in names}

    attribution = "© OpenStreetMap contributors (ODbL 1.0); dated extracts by Geofabrik GmbH"
    atlas = {"schema": ["osm_id", "category", "lon", "lat", "district", "cell"],
             "snapshots": snapshots, "present_names": present_names,
             "license": "ODbL 1.0", "attribution": attribution}
    nonzero = {c: v for c, v in cells.items() if sum(v["cafe"]) + sum(v["restaurant"])}
    insights = {
        "measure": "Cafés and restaurants mapped in OpenStreetMap on each snapshot date "
                   "(amenity=cafe|restaurant, excluding access=no/private, disused or abandoned).",
        "not_measured": "Openings, registrations, closures or business performance.",
        "dates": dates, "city": city, "districts": dict(districts),
        "cells": nonzero, "cells_total": len(grid_ids), "cell_district": district_of, "turnover": churn,
        "hotspot_rule": {"rank": "absolute gain in mapped venues between two snapshots",
                         "min_latest": HOTSPOT_MIN_LATEST, "top": HOTSPOT_TOP,
                         "ties": "larger later count, then cell id"},
        "hotspots": hot, "match_metres": MATCH_METRES, "attribution": attribution,
    }
    write_json(PUBLIC / "atlas.json", atlas)
    write_json(PUBLIC / "insights.json", insights)
    write_json(ROOT / "data/processed/snapshot_coverage.json", evidence)
    write_json(ROOT / "data/osm_manifest.json", {
        "sources": sources, "export_sha256": digest(PUBLIC / "atlas.json"),
        "insights_sha256": digest(PUBLIC / "insights.json"), "named_present_venues": len(present_names)})
    print(json.dumps({"dates": dates, "city": city, "turnover": churn[1:]}, indent=1))


if __name__ == "__main__":
    build()
