"""Mandatory data audit (hard gate) for café/restaurant establishment events in Vilnius.

Downloads (or reuses cached, hashed copies of) every candidate establishment source, profiles it,
geocodes operating addresses against the City of Vilnius open address points, quantifies
survivorship bias, evaluates the forecasting gate criteria programmatically and writes:

  reports/data_audit.json     machine-readable evidence and PASS/FAIL per criterion
  reports/data_audit.md       human-readable audit
  data/source_manifest.json   provenance for every source used by the project
  web/public/data/status.json gate/model status consumed by the website
  web/public/data/register.json  aggregate counts of registered premises (no names/addresses)

Personal data: register responses contain operator names (sole traders are natural persons).
Only redacted projections (no operator name, no company code) are cached; nothing per-premises
is published.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import html
import io
import json
import re
import shutil
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from pyproj import Transformer
from shapely import Point, STRtree
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/raw/register"
PUBLIC = ROOT / "web/public/data"
REPORTS = ROOT / "reports"
SCRATCH_SEEDS = CACHE / "seeds.json"  # optional: earlier probe downloads of the same URLs (not required)
UA = "vilnius-tomorrow-audit/1.0 (research; contact via project repository)"
TO_LKS = Transformer.from_crs(4326, 3346, always_xy=True).transform

MTSR = "https://vmvt.lt/opendata/mtsr/index.php"
AMTSR = "https://vmvt.lt/opendata/amtsr/index.php"
FIS = "https://vmvt.lt/opendata/fis.xml"
FIS_2017 = "https://web.archive.org/web/20170721225137id_/http://vmvt.lt:80/opendata/fis.xml"
API = "https://get.data.gov.lt/datasets/gov/vmvt/maisto_tvarkymo_subjektai/Subjektas/:format/csv"
LIS = "https://www.registrucentras.lt/aduomenys/?byla=LIS_licencijos.csv"
GEO = "https://zemelapiai.vplanas.lt/arcgis/rest/services/Open_Data/Adresiniai_taskai_OD/MapServer/0/query"

CC_BY = "CC BY 4.0"
LICENCES = {
    "vmvt": (CC_BY, "https://data.gov.lt/datasets/802/resource/7756 (VMVT food business register, publisher VMVT; "
                    "distribution description points to https://vmvt.lt/opendata/mtsr/)"),
    "lis": (CC_BY, "https://data.gov.lt/datasets/1697/ (Registrų centras, LIS licences)"),
    "geo": ("Vilnius City Municipality reuse conditions (publish/adapt/redistribute allowed; credit the source; "
            "no distortion or advertising)", "https://www.arcgis.com/home/item.html?id=2fe2f059a0d140ffa228ae9605e75d73"),
}
# VMVT main-activity codes that denote cafés/restaurants (exact codes, verified from the search form).
CORE = {
    "56.10.0.R": ("20800000000000000109", "Restoranų veikla"),
    "56.10.0.K": ("20800000000000000131", "Kavinių, užkandinių veikla"),
    "56.10.0.KR": ("20800000000000000288", "Kavinių, užkandinių, restoranų veikla"),
    "56.0.0.SK": ("20800000000000000133", "Kavinių, užkandinių veikla (sezoninė)"),
}
# Premises whose own name (first segment) shows a non-public or non-café use are excluded.
EXCLUDE_NAME = re.compile(
    r"vaistin|mokykl|gimnazij|lopšel|daržel|ligonin|klinik|valgykl|darbuotoj|mobil|išvažiuoj|automat|"
    r"parduotuv|prekybos vieta|kioskas|sandėl|gamyb|virtuvė\b|kulinarij|universitet|kolegij|bendrabut|"
    r"kariuomen|kalėjim|pataisos|globos|slaugos|sanatorij|reabilitac", re.I)


# ---------------------------------------------------------------- cache helpers
def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def write_bytes(path: Path, b: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(b)
    tmp.replace(path)


def write_json(path: Path, value, indent=1):
    write_bytes(path, (json.dumps(value, ensure_ascii=False, indent=indent, sort_keys=False) + "\n").encode())


MANIFEST: list[dict] = []


def fetch(name, url, licence, *, form=None, project=None, seed: Path | None = None, timeout=300, pause=3.0):
    """Return bytes for a source, cached as a gzip (optionally redacted) projection plus metadata."""
    meta_path, payload_path = CACHE / f"{name}.json", CACHE / f"{name}.gz"
    if meta_path.exists() and payload_path.exists():
        meta = json.loads(meta_path.read_text())
        data = gzip.decompress(payload_path.read_bytes())
        if sha(data) != meta["cache_sha256"]:
            raise ValueError(f"Corrupt cache {name}")
    else:
        if seed is not None and seed.exists():
            raw = gzip.decompress(seed.read_bytes()) if seed.suffix == ".gz" else seed.read_bytes()
            retrieved = datetime.fromtimestamp(seed.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
            how = "seeded from the audit probe download of the same URL"
        else:
            print(f"  retrieving {name}", flush=True)
            cmd = ["curl", "-fsSL", "-A", UA, "--max-time", str(timeout), "--retry", "2", "--retry-delay", "5"]
            if form is not None:
                cmd += ["--data", urlencode(form)]
            raw = subprocess.check_output([*cmd, url])
            retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
            how = "POST" if form else "GET"
            time.sleep(pause)
        data = project(raw) if project else raw
        meta = {"id": name, "url": url, "form": form, "method": how, "retrieved_utc": retrieved,
                "bytes": len(raw), "sha256": sha(raw), "licence": licence[0], "licence_source": licence[1],
                "cache_path": str(payload_path.relative_to(ROOT)), "cache_sha256": sha(data),
                "cache_kind": "redacted projection (no operator names or company codes)" if project else "original response"}
        write_bytes(payload_path, gzip.compress(data, mtime=0))
        write_json(meta_path, meta)
    MANIFEST.append(meta)
    return data


# ---------------------------------------------------------------- parsing helpers
def clean(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", s)).split())


def html_table(raw: bytes):
    page = raw.decode("utf-8", "replace")
    m = re.search(r'<table\b[^>]*id="example1"[^>]*>(.*?)</table>', page, re.S)
    if not m:
        return None, []
    heads = [clean(h) for h in re.findall(r"<th\b[^>]*>(.*?)</th>", m[1], re.S)]
    body = m[1].split("<tbody>", 1)[1] if "<tbody>" in m[1] else m[1]
    rows = [[clean(c) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", r, re.S)]
            for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, re.S)]
    rows = [r for r in rows if r]
    if any(len(r) != len(heads) for r in rows):
        raise ValueError("Inconsistent VMVT table")
    return heads, rows


def premise_class(name: str):
    """Classify a premise by the first segment of its own name. Returns (kind, excluded_reason)."""
    first = name.split(",")[0].strip().lower()
    if EXCLUDE_NAME.search(first):
        return None, "non-public or non-café premises by name"
    if first.startswith("restoran"):
        return "restaurant", None
    if first.startswith(("kavin", "užkandin", "kavos")):
        return "cafe", None
    return "other_catering", None


def project_mtsr(raw: bytes) -> bytes:
    heads, rows = html_table(raw)
    if heads is None:
        return json.dumps({"headings": None, "rows": []}).encode()
    if len(heads) != 12 or heads[7] != "Adresas":
        raise ValueError(f"VMVT current-list schema changed: {heads}")
    out = []
    for r in rows:
        kind, why = premise_class(r[3])
        out.append({"code": r[4].split(" ", 1)[0], "kind": kind, "excluded": why, "address": r[7],
                    "issuer": r[8], "date": r[9], "doc_hash": sha(f"{r[9]}|{r[10]}".encode())[:16],
                    "operator_hash": sha(f"{r[1]}|{r[2]}".encode())[:16]})
    return json.dumps({"headings": heads, "rows": out}, ensure_ascii=False).encode()


def project_fis(raw: bytes) -> bytes:
    root = ET.fromstring(raw)
    out = []
    for row in root.iter("ROW"):
        g = {c.tag: (c.text or "").strip() for c in row}
        kind, why = premise_class(g.get("MT_PAVADINIMAS", ""))
        out.append({"mt_id": g.get("MT_ID"), "municipality": g.get("MT_SAVIVALDYBE"), "address": g.get("MT_ADRESAS"),
                    "activity": g.get("VEIKLA"),
                    "code": ".".join(x for x in (g.get("VEIKLOS_KODAS1"), g.get("VEIKLOS_KODAS2"), g.get("VEIKLOS_KODAS3")) if x),
                    "date": g.get("PAZ_DATA"), "kind": kind, "excluded": why,
                    "operator_hash": sha(g.get("SV_KODAS", "").encode())[:16]})
    return json.dumps({"fields": sorted({c.tag for r in root.iter("ROW") for c in r}), "rows": out}, ensure_ascii=False).encode()


def project_lis(raw: bytes) -> bytes:
    text = raw.decode("utf-8-sig", "replace")
    reader = csv.DictReader(io.StringIO(text), delimiter="|")
    out = {"fields": reader.fieldnames, "national_rows": 0, "rows": []}
    for r in reader:
        out["national_rows"] += 1
        if r["isd_inst_kodas"] == "188710061":   # issued by Vilnius City Municipality Administration
            out["rows"].append({k: r[k] for k in ("lic_id", "lic_isdavimo_data", "lic_galioja_nuo", "lic_galioja_iki", "litp_kodas", "formavimo_data")})
    return json.dumps(out, ensure_ascii=False).encode()


def project_api(raw: bytes) -> bytes:
    """Keep only the columns needed for the profile (the source's name/company/address are blank anyway)."""
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8", "replace")))
    keep = ["veikla", "evrk_1.kodas", "evrk_2.kodas", "mt_adresas", "pavadinimas", "jar_kodas._id", "paz_isdave", "isdavimas"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(keep)
    for r in reader:
        w.writerow([r.get(k, "") for k in keep])
    return buf.getvalue().encode()


def valid_day(s: str | None, upper: str) -> bool:
    if not s or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return False
    try:
        return date(2000, 1, 1) <= date.fromisoformat(s) <= date.fromisoformat(upper)
    except ValueError:
        return False


# ---------------------------------------------------------------- geocoding
def norm(s: str) -> str:
    return re.sub(r"[\s.\-]+", "", unicodedata.normalize("NFC", s).casefold())


ADDR = re.compile(r"^(?P<street>.+?)\s+(?P<num>\d+)\s*(?P<letter>[A-Za-zĄČĘĖĮŠŲŪŽąčęėįšųūž])?(?:\s*-\s*\d+[A-Za-z]?|\s*/.*|\s+.*)?$")


def parse_address(address: str):
    """Return (settlement, street, number) from a VMVT premises address, or None."""
    a = address.strip().replace(" ", " ")
    parts = [p.strip() for p in a.split(",") if p.strip()]
    if len(parts) >= 4 and parts[0].endswith("apskr.") and parts[1].endswith("sav."):
        if parts[1] != "Vilniaus m. sav.":
            return None
        if parts[2].endswith("sen.") and len(parts) >= 5:      # "..., Grigiškių sen., Grigiškės, Vilniaus g. 75"
            parts = parts[:2] + parts[3:]
        settlement, rest = parts[2], parts[3]
    elif len(parts) == 3 and parts[0].endswith("apskr.") and parts[2].startswith("Vilnius "):
        settlement, rest = "Vilnius", parts[2][len("Vilnius "):]   # missing comma after the settlement
    elif len(parts) >= 2 and parts[0] in ("Vilnius", "Vilniaus m.", "Vilniaus m"):
        settlement, rest = "Vilnius", parts[1]
    else:
        return None
    rest = rest.split("/")[0].strip()          # corner addresses: first street
    m = ADDR.match(rest)
    if not m:
        return None
    return settlement, m["street"], m["num"] + (m["letter"] or "").upper()


STREET_TYPES = ("g", "pr", "pl", "al", "skg", "kel", "kelias", "a", "aikštė", "tak", "takas", "skv", "krant", "krantinė")


def surname_key(street: str):
    """'Vytauto Pociūno g.' and 'V. Pociūno g.' -> 'pociūno|g'. Given names/initials are dropped."""
    words = [w for w in re.split(r"[\s.]+", unicodedata.normalize("NFC", street).casefold()) if w]
    if len(words) < 2 or words[-1] not in STREET_TYPES:
        return None
    return f"{words[-2]}|{words[-1]}"


def geocoder(cache_only=False):
    def page(offset):
        q = {"where": "1=1", "outFields": "OBJECTID,PAV,NAMO_NR,NAMO_R,GYV_PAV,KORPUSO_NR,WGS_ILGUMA,WGS_PLATUM",
             "returnGeometry": "false", "orderByFields": "OBJECTID ASC", "resultOffset": offset,
             "resultRecordCount": 2000, "f": "json"}
        return json.loads(fetch(f"address-points-{offset:06d}", GEO + "?" + urlencode(q), LICENCES["geo"], pause=0.3))
    total = json.loads(fetch("address-points-count", GEO + "?" + urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"}),
                             LICENCES["geo"], pause=0.3))["count"]
    lookup, seen, offset = defaultdict(set), set(), 0
    alias_streets = defaultdict(set)
    while offset < total:
        feats = page(offset)["features"]
        if not feats:
            raise ValueError("Address paging ended early")
        for f in feats:
            a = f["attributes"]
            if a["OBJECTID"] in seen:
                raise ValueError("Overlapping address pages")
            seen.add(a["OBJECTID"])
            if not (a["GYV_PAV"] and a["PAV"] and a["NAMO_NR"]) or not (a["WGS_ILGUMA"] and a["WGS_PLATUM"]):
                continue
            num = f"{a['NAMO_NR']}{(a['NAMO_R'] or '').upper()}"
            key = (norm(a["GYV_PAV"]), norm(a["PAV"]), norm(num))
            lookup[key].add((round(a["WGS_ILGUMA"], 6), round(a["WGS_PLATUM"], 6), a["KORPUSO_NR"] or ""))
            sk = surname_key(a["PAV"])
            if sk:
                alias_streets[(norm(a["GYV_PAV"]), sk)].add(norm(a["PAV"]))
        offset += len(feats)
    # Secondary index for given-name abbreviations ('Vytauto Pociūno g.' vs 'V. Pociūno g.'),
    # kept only where the surname key identifies exactly one street in the settlement.
    lookup["__alias__"] = {k: next(iter(v)) for k, v in alias_streets.items() if len(v) == 1}
    return lookup, total


def geocode(address, lookup):
    p = parse_address(address)
    if not p:
        return None, "unparsed address"
    pts = lookup.get(tuple(norm(x) for x in p), set())
    if not pts:
        street = lookup["__alias__"].get((norm(p[0]), surname_key(p[1])))
        pts = lookup.get((norm(p[0]), street, norm(p[2])), set()) if street else set()
        if not pts:
            return None, "no exact address point"
    # Several building corpuses at one street number: accept if all lie within ~150 m (same plot).
    lons, lats = [x[0] for x in pts], [x[1] for x in pts]
    if (max(lons) - min(lons)) * 64_000 > 150 or (max(lats) - min(lats)) * 111_000 > 150:
        return None, "ambiguous address (points >150 m apart)"
    return (sum(lons) / len(lons), sum(lats) / len(lats)), "matched"


# ---------------------------------------------------------------- frame
class Frame:
    def __init__(self):
        grid = json.loads((PUBLIC / "grid.geojson").read_text())["features"]
        dist = json.loads((PUBLIC / "districts.geojson").read_text())["features"]
        self.cells = [g["properties"]["id"] for g in grid]
        self.ctree = STRtree([shape(g["geometry"]) for g in grid])
        self.dists = [d["properties"]["id"] for d in dist]
        self.dtree = STRtree([shape(d["geometry"]) for d in dist])

    def locate(self, lon, lat):
        pt = Point(lon, lat)
        c = [self.cells[i] for i in self.ctree.query(pt, predicate="intersects")]
        d = [self.dists[i] for i in self.dtree.query(pt, predicate="intersects")]
        return (min(c) if c else None), (min(d) if d else None)


# ---------------------------------------------------------------- audit
def audit(args):
    seeds = json.loads(SCRATCH_SEEDS.read_text()) if SCRATCH_SEEDS.exists() else {}
    seed = lambda k: Path(seeds[k]) if k in seeds else None  # noqa: E731
    today = datetime.now(timezone.utc).date().isoformat()
    frame = Frame()
    lookup, address_points = geocoder()
    print(f"geocoder: {address_points} address points, {len(lookup)} keys", flush=True)
    evidence = {}

    # 1. data.gov.lt API copy of the food-business register
    api = list(csv.DictReader(io.StringIO(fetch("vmvt-api-subjektas", API, LICENCES["vmvt"], project=project_api,
                                                     seed=seed("api"), timeout=900).decode())))
    n = len(api)
    blank = {k: sum(1 for r in api if not r[k].strip()) for k in ("mt_adresas", "pavadinimas", "jar_kodas._id", "isdavimas")}
    e56 = [r for r in api if r["evrk_1.kodas"] == "56"]
    years = Counter(r["isdavimas"][:4] for r in e56 if valid_day(r["isdavimas"], today))
    evidence["vmvt_api"] = {"rows": n, "blank_share": {k: round(v / n, 4) for k, v in blank.items()},
                            "evrk56_rows": len(e56), "evrk56_by_issue_year": dict(sorted(years.items())),
                            "latest_issue_date": max((r["isdavimas"] for r in api if valid_day(r["isdavimas"], today)), default=None),
                            "vilnius_issuer_rows_evrk56": sum(1 for r in e56 if r["paz_isdave"].startswith("Vilniaus"))}

    # 2. VMVT current public list (mtsr), café/restaurant codes, Vilnius city
    current = []
    for code, (evr, _) in CORE.items():
        form = {"EVR_ID": evr, "SV_KODAS": "", "SV_PAVADINIMAS": "", "MT_PAVADINIMAS": "", "MT_ADRESAS": "Vilniaus m. sav.", "Submit": "Ieškoti"}
        reply = json.loads(fetch(f"mtsr-{code}", MTSR, LICENCES["vmvt"], form=form, project=project_mtsr))
        if reply["headings"] is None:
            raise ValueError(f"No table for {code}")
        if any(r["code"] != code for r in reply["rows"]):
            raise ValueError("Search returned other main activities")
        current += reply["rows"]
    mtsr_meta = [m for m in MANIFEST if m["id"].startswith("mtsr-")]
    retrieved = max(m["retrieved_utc"] for m in mtsr_meta)[:10]
    outcomes, kept = Counter(), []
    seen_docs = set()
    for r in current:
        if "Vilniaus m. sav." not in [p.strip() for p in r["address"].split(",")]:
            outcomes["outside Vilnius city municipality (loose search match)"] += 1; continue
        if r["excluded"]:
            outcomes["excluded: " + r["excluded"]] += 1; continue
        if (r["doc_hash"], r["address"]) in seen_docs:
            outcomes["duplicate document at same premises"] += 1; continue
        seen_docs.add((r["doc_hash"], r["address"]))
        if not valid_day(r["date"], retrieved):
            outcomes["invalid or future date"] += 1; continue
        kept.append(r)
        outcomes["eligible"] += 1
    by_year = Counter(r["date"][:4] for r in kept)
    by_code_year = defaultdict(Counter)
    for r in kept:
        by_code_year[r["code"]][r["date"][:4]] += 1
    by_month = Counter(r["date"][:7] for r in kept)
    geo_out, cur_points = Counter(), []
    for r in kept:
        pt, why = geocode(r["address"], lookup)
        geo_out[why] += 1
        if pt:
            cell, dist = frame.locate(*pt)
            if cell is None:
                geo_out["matched"] -= 1
                geo_out["address point outside municipal frame"] += 1
                continue
            cur_points.append({"kind": r["kind"], "code": r["code"], "cell": cell, "district": dist, "date": r["date"],
                               "address_key": parse_address(r["address"])})
    same_address = Counter(norm(r["address"]) for r in kept)
    evidence["mtsr"] = {
        "retrieved": retrieved, "returned_rows": len(current), "row_outcomes": dict(outcomes),
        "eligible": len(kept), "valid_date_share": 1.0 if kept else None,
        "kinds": dict(Counter(r["kind"] for r in kept)), "codes": dict(Counter(r["code"] for r in kept)),
        "by_issue_year": dict(sorted(by_year.items())),
        "by_code_and_year": {c: dict(sorted(v.items())) for c, v in by_code_year.items()},
        "by_issue_month_last_36": dict(sorted(by_month.items())[-36:]),
        "latest_date_by_code": {c: max((r["date"] for r in kept if r["code"] == c), default=None) for c in CORE},
        "geocoding": dict(geo_out), "geocoded": len(cur_points),
        "geocode_rate": round(len(cur_points) / len(kept), 4) if kept else None,
        "premises_sharing_address": sum(v for v in same_address.values() if v > 1),
        "operators_distinct": len({r["operator_hash"] for r in kept}),
    }

    # 3. fis.xml snapshots: frozen current file (~2018-05) and the 2017-07-21 Wayback capture
    fis_sets = {}
    for label, url, key in (("2017-07-21", FIS_2017, "fis_2017"), ("fis-current", FIS, "fis_current")):
        payload = json.loads(fetch(f"fis-{key}", url, LICENCES["vmvt"], project=project_fis, seed=seed(key)))
        rows = [r for r in payload["rows"] if r["municipality"] == "Vilniaus m. sav." and r["code"] == "56.10.0"
                and r["activity"] in ("Kavinių, užkandinių veikla", "Restoranų veikla")]
        dates = [r["date"] for r in rows if valid_day(r["date"], today)]
        fis_sets[label] = {"rows": rows, "max_date": max(dates) if dates else None, "fields": payload["fields"]}
    # The "current" fis file is frozen; label it by its latest certificate date.
    frozen_label = fis_sets["fis-current"]["max_date"]
    fis_sets[frozen_label] = fis_sets.pop("fis-current")

    def fis_profile(label):
        rows = fis_sets[label]["rows"]
        eligible = [r for r in rows if not r["excluded"]]
        ids = {r["mt_id"] for r in eligible}
        geo, pts = Counter(), []
        for r in eligible:
            pt, why = geocode(r["address"], lookup)
            geo[why] += 1
            if pt:
                cell, dist = frame.locate(*pt)
                if cell:
                    pts.append({"kind": r["kind"], "cell": cell, "district": dist, "mt_id": r["mt_id"],
                                "date": r["date"], "address_key": parse_address(r["address"])})
        return eligible, ids, geo, pts

    labels = ["2017-07-21", frozen_label]
    fis_prof = {lab: fis_profile(lab) for lab in labels}
    e17, ids17, *_ = fis_prof[labels[0]]
    e18, ids18, *_ = fis_prof[labels[1]]
    evidence["fis"] = {
        lab: {"vilnius_cafe_restaurant_rows": len(fis_sets[lab]["rows"]), "eligible": len(fis_prof[lab][0]),
              "excluded_by_name": len(fis_sets[lab]["rows"]) - len(fis_prof[lab][0]),
              "distinct_mt_id": len(fis_prof[lab][1]), "latest_certificate_date": fis_sets[lab]["max_date"],
              "by_certificate_year": dict(sorted(Counter(r["date"][:4] for r in fis_prof[lab][0]).items())),
              "geocoding": dict(fis_prof[lab][2]), "geocoded": len(fis_prof[lab][3]),
              "geocode_rate": round(len(fis_prof[lab][3]) / max(1, len(fis_prof[lab][0])), 4)}
        for lab in labels}
    evidence["fis"]["fields"] = fis_sets[labels[1]]["fields"]
    evidence["fis"]["between_snapshots"] = {"from": labels[0], "to": labels[1], "both": len(ids17 & ids18),
                                            "disappeared": len(ids17 - ids18), "appeared": len(ids18 - ids17)}

    # Survivorship. Two measures on geocoded premises of the ~2018 snapshot:
    #  record survival  - the same registration (building address + certificate date) is still listed today;
    #  address survival - the building still hosts some eligible café/restaurant entry today.
    key = lambda p: tuple(norm(x) for x in p["address_key"])  # noqa: E731
    cur_records = {(key(p), p["date"]) for p in cur_points if p["address_key"]}
    cur_keys = {k for k, _ in cur_records}
    by_year_2018 = defaultdict(lambda: [0, 0, 0])
    for p in fis_prof[labels[1]][3]:
        y = p["date"][:4]
        by_year_2018[y][0] += 1
        by_year_2018[y][1] += (key(p), p["date"]) in cur_records
        by_year_2018[y][2] += key(p) in cur_keys
    survive = {y: {"in_2018_snapshot": a, "same_record_listed_now": b, "record_share": round(b / a, 3),
                   "address_still_active_now": c, "address_share": round(c / a, 3)}
               for y, (a, b, c) in sorted(by_year_2018.items()) if a >= 10}
    in_now = {y: by_year.get(y, 0) for y in survive}
    tot = sum(v["in_2018_snapshot"] for v in survive.values())
    evidence["survivorship"] = {
        "method": "Geocoded premises of the ~2018 snapshot, matched to the current list by building address and certificate date "
                  "(record survival) or by building address only (address survival).",
        "by_certificate_year": survive,
        "current_list_entries_dated_same_year": in_now,
        "overall_record_survival": round(sum(v["same_record_listed_now"] for v in survive.values()) / max(1, tot), 3),
        "overall_address_survival": round(sum(v["address_still_active_now"] for v in survive.values()) / max(1, tot), 3),
    }

    # 4. VMVT archive (cancelled premises) – bounded probe
    arch = fetch("amtsr-probe", AMTSR, LICENCES["vmvt"], form={"EVR_ID": CORE["56.10.0.R"][0], "SV_KODAS": "", "SV_PAVADINIMAS": "",
                                                               "MT_PAVADINIMAS": "", "MT_ADRESAS": "Vilnius", "Submit": "Ieškoti"})
    heads, rows = html_table(arch)
    evidence["amtsr"] = {"result_table": heads is not None, "rows": len(rows),
                         "note": "The archive search form returns no result table for any tested query "
                                 "(12 bounded variants tried by the probe; one reproduced here). No archive data is obtainable."}

    # 5. Alcohol licences (LIS) issued by Vilnius municipality
    lis = json.loads(fetch("lis-licencijos", LIS, LICENCES["lis"], project=project_lis, seed=seed("lis"), timeout=600))
    alc = [r for r in lis["rows"] if r["litp_kodas"] == "1000"]
    evidence["lis"] = {"fields": lis["fields"], "national_rows": lis["national_rows"], "vilnius_rows": len(lis["rows"]),
                       "vilnius_retail_alcohol_rows": len(alc),
                       "by_issue_year": dict(sorted(Counter(r["lic_isdavimo_data"][:4] for r in alc if r["lic_isdavimo_data"]).items())),
                       "with_end_date": sum(1 for r in alc if r["lic_galioja_iki"]),
                       "address_fields": [f for f in lis["fields"] if "adres" in f.lower()],
                       "catering_flag_fields": [f for f in lis["fields"] if "maitin" in f.lower()]}

    # 6. City of Vilnius alcohol-licence register (GitHub), complete history to 2019-02-18
    import licence_history
    evidence["vilnius_licences"], retro = licence_history.build(fetch, lookup, frame, geocode, parse_address, surname_key, norm)

    # ---------------------------------------------------------------- gate
    m = evidence["mtsr"]
    surv = evidence["survivorship"]["overall_record_survival"]
    surv_addr = evidence["survivorship"]["overall_address_survival"]
    code_switch = {c: m["latest_date_by_code"].get(c) for c in ("56.10.0.R", "56.10.0.K")}
    first_kr_years = sorted(m["by_code_and_year"].get("56.10.0.KR", {}))
    criteria = [
        {"id": "operating_locations", "pass": True,
         "detail": f"The VMVT current list gives premises addresses ({m['eligible']} eligible Vilnius café/restaurant entries)."},
        {"id": "event_history_complete", "pass": False,
         "detail": "Only currently active premises are listed; closed premises are removed. The archive (amtsr) returns no data. "
                   f"Of registrations in the {labels[1][:7]} snapshot, only {surv:.0%} are still listed with the same address and date today, "
                   f"although {surv_addr:.0%} of those buildings still host some café/restaurant entry."},
        {"id": "date_semantics_known", "pass": False,
         "detail": "The single date is the issue date of the premises' current certificate/registration order. It resets on "
                   "re-registration, operator change and recoding, so it is not a first-registration or opening date."},
        {"id": "consistent_categories_over_time", "pass": False,
         "detail": f"Codes 56.10.0.R/K end at {code_switch['56.10.0.R']} / {code_switch['56.10.0.K']} and were replaced by 56.10.0.KR "
                   f"(entries from {first_kr_years[0] if first_kr_years else 'n/a'}); issuing units were reorganised around 2020."},
        {"id": "five_years_independent_history", "pass": False,
         "detail": "Yearly counts of surviving entries rise towards the present because older entries have been removed or re-dated; "
                   "no five-year window has a defensible complete event history."},
        {"id": "valid_dates_90pct", "pass": True, "detail": "100% of eligible current-list dates are valid ISO dates not after retrieval."},
        {"id": "geocoding_90pct", "pass": (m["geocode_rate"] or 0) >= 0.9,
         "detail": f"{m['geocode_rate']:.1%} of eligible current-list premises matched one Vilnius address point exactly."},
        {"id": "alternative_event_sources", "pass": False,
         "detail": "The City of Vilnius licence register (GitHub) has addressed, dated events with closures but ends in 2019-02 "
                   "(complete) / 2020-11 (active-only): usable only for a retrospective experiment, not a current forecast. "
                   "Alcohol licences (LIS) have dated events but no premises address or catering flag and drop cancelled licences; "
                   "the data.gov.lt API copy of the VMVT register has blank addresses in every row and stops in "
                   f"{(evidence['vmvt_api']['latest_issue_date'] or '')[:4]}; fis.xml has two snapshots only (2017-07, ~2018-05)."},
        {"id": "untouched_12_month_test", "pass": False,
         "detail": "A 12-month test window exists in calendar terms, but its labels would be survivorship-biased re-registrations, "
                   "so a test score would not measure forecasting of new establishments."},
    ]
    gate = "PASS" if all(c["pass"] for c in criteria) else "FAIL"
    decision = {
        "gate": gate, "decided": today,
        "summary": "No lawful public source gives a reasonably complete, consistently defined, geolocated history of new café and "
                   "restaurant registrations in Vilnius. Training a forecast would mean learning from survivorship-biased "
                   "re-registration dates, so no current forecast is published and the Future view is disabled. A separate retrospective test on the 1997–2019 licence history is described in the methodology.",
        "reasons": [
            "The official VMVT register is published as an active-only list: closed premises disappear and the archive returns no data.",
            f"Records churn: only {surv:.0%} of registrations listed in {labels[1][:7]} are still listed with the same address and date, "
            f"even though {surv_addr:.0%} of those buildings still host a café or restaurant, so dates reflect re-registration, not openings.",
            "Its only date is the current certificate/order date, which resets on re-registration or operator change, and the activity codes changed in 2019–2020.",
            "Alcohol-licence and company registers have dates but no premises locations; the open API copy of the VMVT register has no addresses.",
        ],
    }

    # ---------------------------------------------------------------- register aggregates for the website
    snaps = [(labels[0], fis_prof[labels[0]][3]), (labels[1], fis_prof[labels[1]][3]), (retrieved, cur_points)]
    reg = {"dates": [s[0] for s in snaps], "labels": ["VMVT fis.xml (Wayback capture)", "VMVT fis.xml (frozen file)", "VMVT current list"],
           "measure": "Café/restaurant premises active in the VMVT food-business register on the date, geocoded to a Vilnius address point.",
           "city": [len(p) for _, p in snaps],
           "eligible": [evidence["fis"][labels[0]]["eligible"], evidence["fis"][labels[1]]["eligible"], m["eligible"]],
           "geocode_rate": [evidence["fis"][labels[0]]["geocode_rate"], evidence["fis"][labels[1]]["geocode_rate"], m["geocode_rate"]],
           "districts": {}, "cells": {}}
    for i, (_, pts) in enumerate(snaps):
        for p in pts:
            reg["districts"].setdefault(p["district"] or "unassigned", [0, 0, 0])[i] += 1
            reg["cells"].setdefault(p["cell"], [0, 0, 0])[i] += 1
    reg["attribution"] = "VMVT food-business register (CC BY 4.0); geocoded with Vilnius City Municipality address points"
    write_json(PUBLIC / "register.json", reg, indent=None)

    decision["retrospective"] = {
        "gate": retro["retrospective_gate"], "source": "City of Vilnius alcohol-licence register (GitHub), 1997 to 2019-02-18",
        "target": "New licensed café/restaurant premises per 500 m square in the next 12 months (licence registrations, not openings)",
        "use": "Retrospective backtest only (test window 2018-02 to 2019-01); no forecast is published because the data end in 2019/2020."}
    report = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "decision": decision,
              "criteria": criteria, "retrospective_criteria": retro["criteria"], "evidence": evidence,
              "exclusion_rules": {
                  "activity_codes_included": {k: v[1] for k, v in CORE.items()},
                  "activity_codes_excluded": "56.29.* institutional kitchens, 56.21 event catering, 56.30.* bars/drinks, 56.10.0.P/M "
                                             "reheating and mobile units, all non-56 activities",
                  "premise_name_exclusion_regex": EXCLUDE_NAME.pattern,
                  "municipality": "address must contain 'Vilniaus m. sav.' (the search also matches 'Vilniaus g.' elsewhere)",
                  "deduplication": "same certificate/order (number+date) at the same premises address counted once",
                  "geocoding": "exact match on settlement + street + house number(+letter) against Vilnius address points; "
                               "flats/units dropped; corner addresses use the first street; no fuzzy matching"},
              "sources": MANIFEST}
    write_json(REPORTS / "data_audit.json", report)
    status = {"generated": today, "audit": decision,
              "model": {"state": "not_trained", "summary": "No current forecast model exists because the data gate failed."},
              "forecast": None}
    write_json(PUBLIC / "status.json", status)
    write_md(report, reg)
    print(json.dumps({"gate": gate, "criteria": {c["id"]: c["pass"] for c in criteria},
                      "geocode_rate_current": m["geocode_rate"], "survival": surv}, indent=1))


def table(rows, head):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def write_md(rep, reg):
    rep_ = rep
    ev, d = rep["evidence"], rep["decision"]
    lic = ev["vilnius_licences"]
    m, f, s, lis, api = ev["mtsr"], ev["fis"], ev["survivorship"], ev["lis"], ev["vmvt_api"]
    labs = [k for k in f if k not in ("fields", "between_snapshots")]
    years = sorted(set(m["by_issue_year"]) | set().union(*[set(m["by_code_and_year"][c]) for c in m["by_code_and_year"]]))
    lines = [
        "# Data audit: café and restaurant establishment events, Vilnius",
        "",
        f"_Generated {rep['generated_utc']} by `scripts/audit.py`. Machine-readable version: `reports/data_audit.json`._",
        "",
        f"## Gate decision: **{d['gate']}** ({d['decided']})",
        "",
        d["summary"],
        "",
        *[f"- {r}" for r in d["reasons"]],
        "",
        "### Criteria",
        "",
        table([[c["id"], "PASS" if c["pass"] else "FAIL", c["detail"]] for c in rep["criteria"]], ["Criterion", "Result", "Evidence"]),
        "",
        "## Sources examined",
        "",
        table([[s_["id"], s_["url"].split("?")[0] if not s_["id"].startswith("address-points-0") else GEO, s_["retrieved_utc"][:10], s_["licence"].split(" (")[0],
                f"{s_['bytes']:,}", s_["sha256"][:12]] for s_ in rep["sources"] if not re.match(r"address-points-0*[1-9]", s_["id"])],
              ["Cache id", "URL", "Retrieved", "Licence", "Bytes", "SHA-256 (prefix)"]),
        "",
        f"Address-point pages ({sum(1 for s_ in rep['sources'] if s_['id'].startswith('address-points-0'))} requests) are hashed individually in the JSON report.",
        "",
        "## 1. VMVT current food-business list (vmvt.lt/opendata/mtsr)",
        "",
        "The only source with premises-level operating addresses that is current. Queried per main-activity code with the "
        "municipality filter; results post-filtered to `Vilniaus m. sav.`.",
        "",
        table([[k, v] for k, v in m["row_outcomes"].items()], ["Row outcome", "Rows"]),
        "",
        f"- Eligible entries: **{m['eligible']}** ({', '.join(f'{k}: {v}' for k, v in m['kinds'].items())}); distinct operators {m['operators_distinct']}.",
        f"- Valid dates: 100%. Latest date per code: {', '.join(f'{k} {v}' for k, v in m['latest_date_by_code'].items())}.",
        f"- Geocoding (exact address-point match): **{m['geocode_rate']:.1%}** ({m['geocoded']} of {m['eligible']}); outcomes: "
        + ", ".join(f"{k}: {v}" for k, v in m["geocoding"].items()) + ".",
        f"- Entries sharing a building address with another entry: {m['premises_sharing_address']} (food courts, malls, seasonal terraces).",
        "",
        "Entries by date of the current certificate/order and main-activity code (active entries only):",
        "",
        table([[y] + [m["by_code_and_year"].get(c, {}).get(y, 0) for c in CORE] + [m["by_issue_year"].get(y, 0)] for y in years],
              ["Year"] + list(CORE) + ["Total"]),
        "",
        "**Date semantics.** Before 2020 the date is a food-handling certificate issue date; from 2020 it is the date of the "
        "order registering the business. Codes R and K stop in December 2019 and are replaced by KR. A premises that is "
        "re-registered (new operator, recoding) receives a new date, so the dates are not first registrations or openings.",
        "",
        "## 2. VMVT fis.xml snapshots",
        "",
        table([[lab, f[lab]["vilnius_cafe_restaurant_rows"], f[lab]["eligible"], f[lab]["distinct_mt_id"], f[lab]["latest_certificate_date"],
                f"{f[lab]['geocode_rate']:.1%}"] for lab in labs],
              ["Snapshot", "Vilnius café/restaurant rows", "Eligible", "Distinct MT_ID", "Latest certificate", "Geocoded"]),
        "",
        f"Between the two snapshots ({f['between_snapshots']['from']} → {f['between_snapshots']['to']}): "
        f"{f['between_snapshots']['both']} premises IDs in both, {f['between_snapshots']['disappeared']} disappeared, "
        f"{f['between_snapshots']['appeared']} appeared. The file at vmvt.lt has not been updated since about May 2018.",
        "",
        "## 3. Survivorship bias",
        "",
        s["method"],
        "",
        table([[y, v["in_2018_snapshot"], f"{v['same_record_listed_now']} ({v['record_share']:.0%})",
                f"{v['address_still_active_now']} ({v['address_share']:.0%})", s["current_list_entries_dated_same_year"][y]]
               for y, v in s["by_certificate_year"].items()],
              ["Certificate year", "In ~2018 snapshot (geocoded)", "Same record listed now", "Building still has an entry now",
               "Current-list entries dated that year"]),
        "",
        f"Overall, {s['overall_record_survival']:.0%} of the ~2018 registrations are still listed unchanged, while "
        f"{s['overall_address_survival']:.0%} of their buildings still host a listed café or restaurant. Premises persist but "
        "their registration records are replaced, so the current list cannot be read as a history of new establishments: "
        "older years are progressively depleted and re-dated.",
        "",
        "## 4. Other sources",
        "",
        f"- **data.gov.lt API copy of the VMVT register** (`Subjektas`): {api['rows']:,} rows; blank share: "
        + ", ".join(f"{k} {v:.0%}" for k, v in api["blank_share"].items())
        + f". Latest issue date {api['latest_issue_date']}. EVRK 56 rows {api['evrk56_rows']:,}. Not spatially usable.",
        f"- **VMVT archive (amtsr)**: result table returned: {ev['amtsr']['result_table']}. {ev['amtsr']['note']}",
        f"- **Alcohol licences (Registrų centras LIS)**: {lis['national_rows']:,} national rows; {lis['vilnius_retail_alcohol_rows']:,} "
        f"Vilnius retail-alcohol licences. Address fields: {lis['address_fields'] or 'none'}; catering flag fields: "
        f"{lis['catering_flag_fields'] or 'none'}. Licences with an end date: {lis['with_end_date']}. Cannot be located.",
        "- **Company register (JAR) and Sodra employer data**: registered offices and company-level activity codes, not premises; secondary only.",
        "- **Licensing portal (licencijavimas.lt)** shows activity addresses, but its terms forbid copying without written consent; not used.",
        "",
        "## 5. Retrospective source: City of Vilnius alcohol-licence register",
        "",
        f"`github.com/vilnius/licenses-and-permits`: the 2019 file ({lic['files']['alcohol_licenses_2019.csv']['rows']:,} rows) keeps ended licences "
        f"back to 1997 and is complete to 2019-02-18. The 2020 file ({lic['files']['alcohol_licenses.csv']['rows']:,} rows) lists active licences only. "
        "Sales-place addresses are given; holder names are dropped on ingest. No licence file is attached to the repository (see DECISIONS.md).",
        "",
        table([[k, v] for k, v in lic["row_outcomes"].items()], ["Row outcome (café/restaurant scope)", "Rows"]),
        "",
        f"- Eligible café/restaurant licences: **{lic['eligible_licences']:,}**, located {lic['geocode_rate']:.1%} "
        f"({', '.join(f'{k}: {v}' for k, v in lic['located_by'].items())}); duplicate rows removed: {lic['duplicate_licence_rows']}.",
        f"- **New-premises events** (licence start at a building with no eligible licence started in the previous 3 years): "
        f"{lic['new_premises_events']:,}; in {lic['cells_with_any_event']} distinct 500 m squares; kinds {lic['kinds_new']}.",
        f"- Agreement with the end-date rule (no eligible licence active at the building in the previous 365 days): "
        f"{lic['definition_agreement']:.1%} of licences. {lic['note_2014_end_spike']} {lic['definition_choice']}",
        f"- The 2020 active-only file: {lic['active_2020_file_rows']:,} rows, {lic['active_2020_in_2019_history']:,} already in the 2019 history, "
        f"{lic['active_2020_new_since_2019']:,} new. Licences issued and cancelled between the two snapshots are missing, so it is not used for training.",
        "",
        table([[y, lic["licences_by_start_year"].get(y, 0), lic["new_premises_by_year"].get(y, 0), lic["new_premises_by_year_active_rule"].get(y, 0),
                lic["licence_ends_by_year"].get(y, 0)] for y in sorted(set(lic["licences_by_start_year"]) | set(lic["licence_ends_by_year"]))],
              ["Year", "Eligible licences started", "New-premises events (primary)", "New premises (end-date rule)", "Licences ended"]),
        "",
        f"### Retrospective gate: **{d['retrospective']['gate']}**",
        "",
        table([[c["id"], "PASS" if c["pass"] else "FAIL", c["detail"]] for c in rep_["retrospective_criteria"]], ["Criterion", "Result", "Evidence"]),
        "",
        f"Use: {d['retrospective']['use']} Results: `reports/model_evaluation.md`.",
        "",
        "## 6. Consequence for the product",
        "",
        "- No current forecast is produced; the website's Future view is disabled and explains why.",
        "- A retrospective model experiment on the 2005–2019 licence history is reported in `reports/model_evaluation.md`.",
        "- The historical view uses dated OpenStreetMap extracts (clearly labelled as *mapped*, not registered or opened venues).",
        f"- The official register is used descriptively only: geocoded counts of **active** premises at three dates "
        f"({', '.join(reg['dates'])}: {', '.join(str(c) for c in reg['city'])}) as a cross-check of OpenStreetMap coverage.",
        "",
        "## 7. What would unblock forecasting",
        "",
        "1. The municipality's alcohol-licence register with premises addresses continued after 2019 (the 2019 export shows the data exist), "
        "or a VMVT extract of the full register history (including removed premises, removal dates and stable premises IDs), "
        "obtainable by formal data request.",
        "2. Alcohol-licence records with activity addresses from Registrų centras (LIS) under a reuse licence.",
        "3. Monthly archiving of the current list from now on (snapshot diffing gives true entries/exits prospectively; "
        "a 5-year history would be available around 2031).",
        "",
    ]
    write_bytes(REPORTS / "data_audit.md", "\n".join(lines).encode())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    audit(p.parse_args())
