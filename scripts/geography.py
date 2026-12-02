"""Export official address-register polygons, a metric grid and an offline OSM base."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import osmium
from pyproj import Transformer
import shapely
from shapely.geometry import box, mapping
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
FROZEN = ROOT / "data/snapshots/geography"
WEB = ROOT / "web/public/data"
PBF = RAW / "lithuania-261201.osm.pbf"
PBF_URL = "https://download.geofabrik.de/europe/lithuania/lithuania-261201.osm.pbf"
PBF_HASH = "d8f8812aa9e0e5b52a1b68d8a4274052e6afeaaa6d7d1b3d80483d082571a8b5"
API = "https://get.data.gov.lt/datasets/gov/rc/ar/"
SOURCES = {
    "districts": (API + "graseniunija/GraSeniunija?savivaldybe.sav_kodas=13&sort(sen_kodas)", "1346", "seniunijos"),
    "municipality": (API + "grasavivaldybe/GraSavivaldybe?sav_kodas=13", "1345", "savivaldybes"),
}
TO_WEB = Transformer.from_crs(3346, 4326, always_xy=True).transform
TO_METRES = Transformer.from_crs(4326, 3346, always_xy=True).transform
NAMES = dict(zip(range(1301, 1322), [
    "Antakalnis", "Fabijoniškės", "Justiniškės", "Karoliniškės", "Lazdynai",
    "Naujamiestis", "Naujininkai", "Naujoji Vilnia", "Paneriai", "Pašilaičiai",
    "Pilaitė", "Rasos", "Verkiai", "Senamiestis", "Šeškinė", "Šnipiškės",
    "Vilkpėdė", "Viršuliškės", "Žirmūnai", "Žvėrynas", "Grigiškės",
], strict=True))
MAJOR = {"motorway", "trunk", "primary", "secondary", "tertiary",
         "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}
SMALL = {"residential", "unclassified", "living_street", "pedestrian"}
CENTRAL = box(25.24, 54.658, 25.325, 54.709)
BBOX = (24.97, 54.54, 25.55, 54.86)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def source_rows(key):
    return json.loads(gzip.decompress((FROZEN / f"{key}.json.gz").read_bytes()))["_data"]


def metric_polygon(row, field):
    # The source WKT follows LKS-94's northing-first axis order.
    return transform(lambda north, east: (east, north), shapely.from_wkt(row[field]))


def cell_id(easting, northing, size=500):
    return f"E{math.floor(easting / size)*size}N{math.floor(northing / size)*size}"


def polygon_parts(geom):
    if geom.geom_type == "Polygon":
        return [geom] if geom.area else []
    if not hasattr(geom, "geoms"):
        return []
    return [p for child in geom.geoms for p in polygon_parts(child)]


def grid_cells(boundary, size=500):
    west, south, east, north = boundary.bounds
    # National-grid origin (0,0) anchors IDs across future releases.
    for e in range(math.floor(west / size)*size, math.ceil(east / size)*size, size):
        for n in range(math.floor(south / size)*size, math.ceil(north / size)*size, size):
            square = box(e,n,e+size,n+size)
            if boundary.covers(square):
                yield cell_id(e,n,size), square
            elif boundary.intersects(square):
                clipped = polygon_parts(boundary.intersection(square))
                if clipped:
                    yield cell_id(e,n,size), shapely.union_all(clipped)


def feature(geom, properties, precision=7):
    rounded = shapely.transform(geom, lambda coords: np.round(coords, precision))
    return {"type":"Feature","properties":properties,"geometry":mapping(rounded)}


def write_json(path, obj, pretty=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    with part.open("w") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2 if pretty else None,
                  separators=None if pretty else (",",":"), allow_nan=False)
        stream.write("\n")
    part.replace(path)


def export_polygons():
    district_rows = source_rows("districts")
    city = metric_polygon(source_rows("municipality")[0], "savivaldybes")
    districts = []
    for row in district_rows:
        area = metric_polygon(row,"seniunijos")
        geom = transform(TO_WEB, area)
        center = transform(TO_WEB, area.representative_point())
        districts.append(feature(geom, {
            "id":str(row["sen_kodas"]), "name":NAMES[row["sen_kodas"]],
            "official_name":row["pavadinimas"], "area_km2":round(area.area / 1e6, 5),
            "center":[round(center.x,7),round(center.y,7)],
            "bbox":[round(x,7) for x in geom.bounds],
        }))
    grid = [feature(transform(TO_WEB, geom), {"id":ident, "area_m2":round(geom.area,3)})
            for ident, geom in grid_cells(city)]
    for name, features in [("districts",districts),("grid",grid)]:
        write_json(WEB / f"{name}.geojson", {"type":"FeatureCollection","features":features})
    return city


def pbf_source():
    if not PBF.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        part = PBF.with_suffix(".pbf.geography-part")
        subprocess.run(["curl","--fail","--location","--show-error","--silent",
                        "--max-time","480",PBF_URL,"-o",str(part)],check=True)
        if digest(part) != PBF_HASH:
            raise ValueError("Downloaded PBF differs from frozen release")
        part.replace(PBF)
    if digest(PBF) != PBF_HASH:
        raise ValueError(f"Unexpected digest for {PBF}. Restore the pinned release.")
    return PBF


def cartographic_kind(tags):
    highway = tags.get("highway")
    if highway in MAJOR:
        return "road"
    if highway in SMALL:
        return "street"
    if tags.get("natural") == "water" or tags.get("waterway") == "riverbank":
        return "water"
    if tags.get("waterway") in {"river","canal","stream"}:
        return "river"
    if (tags.get("leisure") in {"park","garden"} or tags.get("natural") == "wood"
            or tags.get("landuse") in {"forest","village_green","recreation_ground"}):
        return "green"
    if tags.get("building") not in {None,"no"}:
        return "building"
    return None


def context_extract(pbf, output):
    # Filter by ID in native bitsets before constructing any area geometry.
    inside = osmium.index.IdSet()
    core = osmium.index.IdSet()
    west,south,east,north = BBOX
    cw,cs,ce,cn = CENTRAL.bounds
    for node in osmium.FileProcessor(pbf, osmium.osm.NODE):
        lon = node.location.lon
        if west <= lon <= east:
            lat = node.location.lat
            if south <= lat <= north:
                inside.set(node.id)
                if cw <= lon <= ce and cs <= lat <= cn:
                    core.set(node.id)
    near_ways = osmium.index.IdSet()
    with osmium.BackReferenceWriter(output, pbf) as writer:
        for way in osmium.FileProcessor(pbf, osmium.osm.WAY):
            if len(way.nodes) < 2:
                continue
            if not (way.nodes[0].ref in inside or way.nodes[-1].ref in inside):
                continue
            near_ways.set(way.id)
            kind = cartographic_kind(way.tags)
            if kind and (kind != "building" or way.nodes[0].ref in core):
                writer.add_way(way)
        for rel in osmium.FileProcessor(pbf, osmium.osm.RELATION):
            if rel.tags.get("type") == "multipolygon" and cartographic_kind(rel.tags) in {"water","green"}:
                if any(m.type == "w" and m.ref in near_ways for m in rel.members):
                    writer.add_relation(rel)


def export_context(pbf):
    features = []
    factory = osmium.geom.WKBFactory()
    invalid = 0
    clip = box(*BBOX)
    with tempfile.TemporaryDirectory() as work:
        extract = Path(work) / "vilnius.osm.pbf"
        context_extract(pbf, extract)
        objects = osmium.FileProcessor(extract).with_locations().with_areas()
        for obj in objects:
            if not (obj.is_area() or obj.is_way()):
                continue
            kind = cartographic_kind(obj.tags)
            if not kind:
                continue
            linear = kind in {"road","street","river"}
            if obj.is_area() == linear:
                continue
            try:
                wkb = factory.create_linestring(obj) if linear else factory.create_multipolygon(obj)
            except RuntimeError:
                invalid += 1
                continue
            geom = shapely.from_wkb(wkb)
            if not geom.is_valid:
                geom = shapely.make_valid(geom)
            geom = geom.intersection(CENTRAL if kind == "building" else clip)
            if geom.is_empty:
                continue
            # Simplify the illustrative base only. Boundaries and grid retain source detail.
            tolerance = 0.000018 if kind == "building" else 0.00004
            geom = geom.simplify(tolerance)
            if kind in {"water","green"} and geom.area < 0.0000008:
                continue
            if geom.geom_type not in {"Polygon","MultiPolygon","LineString","MultiLineString"}:
                continue
            props = {"kind":kind}
            if kind != "building" and obj.tags.get("name"):
                props["name"] = obj.tags.get("name")
            features.append(feature(geom,props,6))
    write_json(WEB / "context.geojson", {"type":"FeatureCollection","features":features})
    print(f"Context: {dict(Counter(f['properties']['kind'] for f in features))}, invalid source geometries skipped: {invalid}")
    return invalid


def manifest(city, invalid):
    sources = []
    for name, (url,catalog,field) in SOURCES.items():
        rows = source_rows(name)
        frozen = FROZEN / f"{name}.json.gz"
        sources.append({
            "name":name,"provider":"VĮ Registrų centras, Lietuvos Respublikos adresų registras",
            "url":url,"catalogue":f"https://data.gov.lt/datasets/{catalog}/",
            "licence":"CC BY 4.0","licence_url":"https://creativecommons.org/licenses/by/4.0/",
            "retrieved":"2026-12-02","formation_dates":sorted({r["formavimo_data"] for r in rows}),
            "rows":len(rows),"fields":list(rows[0]),"geometry_field":field,
            "source_crs":"EPSG:3346 (WKT northing, easting)",
            "cache":str(frozen.relative_to(ROOT)),"cache_sha256":digest(frozen),
            "uncompressed_sha256":hashlib.sha256(gzip.decompress(frozen.read_bytes())).hexdigest(),
        })
    sources.append({
        "name":"OpenStreetMap cartographic context","provider":"OpenStreetMap contributors via Geofabrik",
        "url":PBF_URL,"catalogue":"https://download.geofabrik.de/europe/lithuania.html",
        "retrieved":"2026-12-02","snapshot_timestamp":osmium.io.Reader(str(PBF)).header().get("osmosis_replication_timestamp"),
        "licence":"ODbL 1.0","licence_url":"https://www.openstreetmap.org/copyright",
        "cache":str(PBF.relative_to(ROOT)),"sha256":PBF_HASH,"bytes":PBF.stat().st_size,
        "schema":"OSM PBF nodes with WGS84 positions, ways with node references, relations with members and tags",
        "invalid_source_geometries_skipped":invalid,
    })
    outputs = {}
    for name in ["grid","districts","context"]:
        path = WEB / f"{name}.geojson"
        data = json.loads(path.read_bytes())
        outputs[name] = {"path":str(path.relative_to(ROOT)), "sha256":digest(path),
                         "features":len(data["features"]),"bytes":path.stat().st_size,"crs":"WGS84",
                         "schema":sorted(set().union(*(f["properties"] for f in data["features"])))}
        if name == "context":
            outputs[name]["by_kind"] = dict(sorted(Counter(f["properties"]["kind"] for f in data["features"]).items()))
    write_json(ROOT / "data/geo_manifest.json", {
        "version":"lt-ar-202510-osm-261201-grid500-v1", "sources":sources,"outputs":outputs,
        "municipal_area_m2":city.area, "municipal_bounds_wgs84":transform(TO_WEB,city).bounds,
    },pretty=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boundaries-only", action="store_true",help="Rebuild the district and grid layers only")
    args = parser.parse_args()
    municipality = export_polygons()
    if not args.boundaries_only:
        skipped = export_context(pbf_source())
        manifest(municipality, skipped)
