"""Audit optional context sources. Run from any directory with Python 3.11+ and curl."""
import argparse
import hashlib
import json
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/raw/context"
MANIFEST = ROOT / "data/context_manifest.json"
FLOW = "https://get.data.gov.lt/datasets/gov/sp/keleiviu_srautai"
CENSUS = "https://services-eu1.arcgis.com/rHAjZpbf6qHK8UCL/ArcGIS/rest/services/grid100/FeatureServer/0"
PERMITS = "https://www.geoportal.lt/mapproxy/rest/services/infostatyba_duomenys/MapServer/0"
GRPK = "https://www.geoportal.lt/arcgis/rest/services/NZT/GRPK/MapServer"
GEO = "https://www.geoportal.lt/geoportal/atviri-duomenys"
BY = "CC BY 4.0"
GEOMETRY = dict(geometry="25.26,54.67,25.32,54.71", inSR=4326,
                geometryType="esriGeometryEnvelope", spatialRel="esriSpatialRelIntersects")
CENSUS_META = "https://www.arcgis.com/sharing/rest/content/items/7431d9532fd1439c9fb54177fbd09edb?f=json"
PERMIT_LICENSE = "Public map query. No explicit redistribution licence verified for this service."
GRPK_LICENSE = "Viewer query only. CC BY 4.0 is explicit for the separate GRPK open subset."


def sample(base, fields, order, where="1=1"):
    query = dict(where=where, **GEOMETRY, outFields=fields, returnGeometry="true", outSR=4326,
                 orderByFields=order, resultRecordCount=20, f="json")
    return base + "/query?" + urlencode(query)


def definitions():
    fields = "object_id,dokumento_reg_data,iraso_data,dok_statusas,dok_tipo_kodas,dokumento_kategorija"
    stats = [{"statisticType": stat, "onStatisticField": column, "outStatisticFieldName": name}
             for stat, column, name in [("count","object_id","all_rows"),("count","dokumento_reg_data","dated_rows"),
                                        ("min","dokumento_reg_data","min_doc"),("max","dokumento_reg_data","max_doc")]]
    permit_stats = PERMITS + "/query?" + urlencode(dict(**GEOMETRY, where="1=1", outStatistics=json.dumps(stats), f="json"))
    for name, url in [
        ("judu_stops", FLOW + "/Stotele/:format/json?limit(20)"),
        ("judu_journeys", FLOW + "/Kelione/:format/json?limit(20)"),
    ]:
        yield name, url, "SĮ Susisiekimo paslaugos via Valstybės duomenų agentūra", BY, "https://data.gov.lt/datasets/3901/?resource_version=1503"
    yield "census_2021", sample(CENSUS, "GRID_ID,GYV_PAV,POP", "OBJECTID"), "Lietuvos statistikos departamentas", BY, CENSUS_META
    for name, url in [
        ("permits_all", sample(PERMITS, fields, "object_id")),
        ("permits_dated", sample(PERMITS, fields, "object_id", "dokumento_reg_data IS NOT NULL")),
        ("permit_summary", permit_stats),
    ]:
        yield name, url, "Statybos sektoriaus vystymo agentūra / InfoStatyba", PERMIT_LICENSE, "https://data.gov.lt/datasets/3740/"
    for name, layer, fields in [
        ("roads", 11, "OBJECTID,GKODAS,KATEGOR,Suk_DATA,Red_DATA"),
        ("buildings", 22, "OBJECTID,GKODAS,PASK,Suk_DATA,Red_DATA"),
    ]:
        yield name, sample(f"{GRPK}/{layer}", fields, "OBJECTID"), "GRPK / Lietuvos Respublikos aplinkos ministerija", GRPK_LICENSE, GEO


def iso_date(value):
    return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat() if isinstance(value, int) else value


def inspect(payload, name):
    if "error" in payload or "errors" in payload:
        raise ValueError(str(payload.get("error", payload.get("errors"))))
    if "_data" in payload:
        rows = payload["_data"]
    else:
        rows = [f["attributes"] for f in payload["features"]]
    if name == "permit_summary":
        return {"coverage_in_query_envelope": {k: iso_date(v) if k.endswith("_doc") else v for k,v in rows[0].items()}}
    if not rows:
        raise ValueError("Empty sample")
    fields = list(rows[0])
    output = {"sample_rows": len(rows), "sample_fields": fields,
              "sample_missing": {k: sum(row.get(k) in (None, "") for row in rows) for k in fields},
              "sample_identical_attribute_rows": len(rows)-len({json.dumps(r,sort_keys=True) for r in rows})}
    geometric = [f.get("geometry", {}) for f in payload.get("features", [])]
    if geometric:
        points = []
        for geom in geometric:
            if "x" in geom:
                points.append([geom["x"], geom["y"]])
            else:
                points.extend(p for line in geom.get("rings", geom.get("paths", [])) for p in line)
        output["returned_crs"] = payload["spatialReference"]
        output["sample_geom_present"] = sum(bool(g) for g in geometric)
        if points:
            x,y = zip(*[p[:2] for p in points])
            output["sample_vertex_bounds_lon_lat"] = [min(x),min(y),max(x),max(y)]
    if name.startswith("judu_"):
        column = "atvykimo_laikas" if name.endswith("stops") else "data"
        dates = [r[column] for r in rows if r[column]]
        output["sample_time_range"] = [min(dates), max(dates)] if dates else None
        if name.endswith("stops"):
            output["first_stop_geometry_as_supplied"] = rows[0]["geometrija_wkt"]
    if name.startswith("permits_"):
        output["sample_document_categories"] = dict(Counter(r["dokumento_kategorija"] or "(missing)" for r in rows))
        dates = [r["dokumento_reg_data"] for r in rows if r["dokumento_reg_data"] is not None]
        output["sample_document_date_range"] = [iso_date(min(dates)), iso_date(max(dates))] if dates else None
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Repeat all bounded network requests")
    options = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    records = []
    previous = {r["id"]: r for r in json.loads(MANIFEST.read_text())["probes"]} if MANIFEST.exists() else {}
    for name, url, publisher, license_name, metadata in definitions():
        old = previous.get(name, {})
        cached = CACHE / (name + ".json")
        if not options.refresh and old.get("url") == url and old.get("status") == "inspected":
            if old.get("local_cache") and cached.exists():
                if hashlib.sha256(cached.read_bytes()).hexdigest() != old["sha256"]:
                    raise ValueError(f"{cached}: cached response hash differs")
            if not old.get("local_cache") or cached.exists():
                records.append(old)
                continue
        result = dict(id=name, url=url, publisher=publisher, metadata=metadata, licence=license_name,
                      retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), use="candidate only")
        try:
            response = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                                       "--connect-timeout", "6", "--max-time", "25", "--max-filesize",
                                       "2000000", url], capture_output=True, check=True)
            data = response.stdout
            details = inspect(json.loads(data), name)
            result.update(status="inspected", bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **details)
            if license_name == BY:
                cached.write_bytes(data)
                result["local_cache"] = str(cached.relative_to(ROOT))
        except (ValueError, KeyError, subprocess.CalledProcessError) as err:
            result.update(status="unavailable", detail=str(err))
        records.append(result)
    doc = {"scope": "Small deterministic-order API samples for optional features. No training or website input.",
           "coordinate_query": "Central Vilnius WGS84 envelope 25.26,54.67,25.32,54.71 for ArcGIS. Not a municipal summary.",
           "probes": records}
    tmp = MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(MANIFEST)
    for result in records:
        print(result["id"], result["status"], result.get("sample_rows", result.get("coverage_in_query_envelope", result.get("detail", ""))))


if __name__ == "__main__":
    main()
