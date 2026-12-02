"""Extract a minimal, reproducible cartographic inventory from dated Geofabrik OSM files."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

import osmium as osm
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/processed/snapshots"
RAW = ROOT / "data/raw"
# Every 1 January extract Geofabrik publishes for Lithuania (2014-2026), plus the
# latest dated extract. The last entry is kept on disk; the others are deleted after
# hashing and extraction to fit the local disk budget.
EDITIONS = tuple(f"{y:02d}0101" for y in range(14, 27)) + ("261201",)
SOURCE = "https://download.geofabrik.de/europe/lithuania/lithuania-{}.osm.pbf"
# Wide spatial prefilter. Publication uses the official municipal polygon.
BBOX = (24.9, 54.45, 25.6, 54.95)
KINDS = {"cafe", "restaurant"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(path)


def in_box(x, y):
    west, south, east, north = BBOX
    return west <= x <= east and south <= y <= north


def extract(path):
    fp = osm.FileProcessor(path)
    asof = fp.header.get("osmosis_replication_timestamp")
    pts, ways, counts = [], {}, Counter()
    for obj in fp.with_filter(osm.filter.KeyFilter("amenity")):
        kind = obj.tags.get("amenity")
        if kind not in KINDS:
            continue
        if obj.tags.get("access") in {"no", "private"} or obj.tags.get("disused") == "yes" or obj.tags.get("abandoned") == "yes":
            counts["excluded_restricted_or_inactive_country"] += 1
            continue
        if obj.is_node():
            x, y = obj.location.lon, obj.location.lat
            if in_box(x, y):
                pts.append([f"n{obj.id}", kind, x, y])
        elif obj.is_way() and obj.is_closed() and len(obj.nodes) >= 4:
            ways[obj.id] = (kind, [n.ref for n in obj.nodes])
        else:
            counts["excluded_other_geometry_country"] += 1
    refs = {ref for _, nodes in ways.values() for ref in nodes}
    locations = {}
    if refs:
        for n in osm.FileProcessor(path, osm.osm.NODE).with_filter(osm.filter.IdFilter(refs)):
            locations[n.id] = (n.location.lon, n.location.lat)
    for way_id, (kind, nodes) in ways.items():
        if any(n not in locations for n in nodes):
            counts["incomplete_way_country"] += 1
            continue
        coords = [locations[n] for n in nodes]
        polygon = Polygon(coords)
        if polygon.is_empty or not polygon.is_valid or polygon.area == 0:
            counts["invalid_way_country"] += 1
            continue
        loc = polygon.representative_point()
        if in_box(loc.x, loc.y):
            pts.append([f"w{way_id}", kind, round(loc.x, 7), round(loc.y, 7)])
    if len({r[0] for r in pts}) != len(pts):
        raise ValueError("Duplicate OSM object within snapshot")
    return asof, sorted(pts), dict(counts)


def acquire(edition, keep=False):
    cache = CACHE / f"{edition}.json"
    manifest = CACHE / f"{edition}.source.json"
    if cache.exists() and manifest.exists():
        record = json.loads(manifest.read_text())
        if digest(cache) != record["extract_sha256"]:
            raise ValueError(f"Corrupt normalized cache: {cache}")
        return record
    RAW.mkdir(parents=True, exist_ok=True)
    pbf = RAW / f"lithuania-{edition}.osm.pbf"
    if not pbf.is_file():
        temp = pbf.with_suffix(".download")
        subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "1",
                        "--max-time", "480", "-o", str(temp), SOURCE.format(edition)], check=True)
        temp.replace(pbf)
    print(f"Extracting {edition} ({pbf.stat().st_size:,} bytes)", flush=True)
    asof, rows, excluded = extract(pbf)
    # Older PBF extracts may omit a replication timestamp. The dated edition is then
    # the only available temporal precision; do not infer an hour from the filename.
    date = asof[:10] if asof else datetime.strptime(edition, "%y%m%d").date().isoformat()
    write_json(cache, {"edition": edition, "date": date, "rows": rows})
    record = {"edition": edition, "url": SOURCE.format(edition), "license": "ODbL 1.0",
              "license_url": "https://www.openstreetmap.org/copyright",
              "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "replication_timestamp": asof or None, "edition_date": datetime.strptime(edition, "%y%m%d").date().isoformat(),
              "bytes": pbf.stat().st_size, "raw_sha256": digest(pbf), "extract_sha256": digest(cache),
              "schema": ["osm_type_and_id", "amenity", "longitude", "latitude"], "bbox": BBOX,
              "bbox_records": len(rows), "national_exclusions": excluded}
    write_json(manifest, record)
    if not keep and edition != EDITIONS[-1]:
        pbf.unlink()
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editions", nargs="+", choices=EDITIONS, default=EDITIONS)
    parser.add_argument("--keep-raw", action="store_true")
    args = parser.parse_args()
    for edition in args.editions:
        print(acquire(edition, args.keep_raw)["bbox_records"], flush=True)
