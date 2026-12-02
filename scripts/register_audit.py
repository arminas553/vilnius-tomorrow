"""Audit VMVT certificate sources and geocode a descriptive current-list subset.

The public outputs are aggregates. The cache keeps a redacted projection for
sources containing people and the original response's hash for provenance.
"""
import argparse
import csv
import gzip
import hashlib
import html
import io
import json
import re
import subprocess
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/raw/register"
API = "https://get.data.gov.lt/datasets/gov/vmvt/"
MODEL = "maisto_tvarkymo_subjektai/Subjektas/:format/csv"
PUBLIC_LIST = "https://vmvt.lt/opendata/mtsr/index.php"
ARCHIVE = "https://vmvt.lt/opendata/amtsr/index.php"
GEO = "https://zemelapiai.vplanas.lt/arcgis/rest/services/Open_Data/Adresiniai_taskai_OD/MapServer/0/query"
GEO_TERMS = "https://www.arcgis.com/home/item.html?id=2fe2f059a0d140ffa228ae9605e75d73"
CATALOG = "https://data.gov.lt/datasets/802/?resource_version=856"
TERMS = "https://data.gov.lt/datasets/802/resource/7756"
SOURCE_REPORT = "https://vmvt.lrv.lt/public/canonical/1769777973/4315/KRA%20d%C4%97l%20alkoholio.pdf#page=53"
MANIFEST = "https://raw.githubusercontent.com/atviriduomenys/manifest/7b11d4b6c1ebe6ed32d351e1c11768e771c8ed90/datasets/gov/vmvt/maisto_tvarkymo_subjektai.csv"
GROUPS = {
    "56.10.0.R": ("20800000000000000109", "Restoranų veikla"),
    "56.10.0.K": ("20800000000000000131", "Kavinių, užkandinių veikla"),
    "56.10.0.KR": ("20800000000000000288", "Kavinių, užkandinių, restoranų veikla"),
    "56.0.0.SK": ("20800000000000000133", "Kavinių, užkandinių veikla (sezoninė)"),
}
REGISTER_LICENSE = "CC BY 4.0, VMVT; https://creativecommons.org/licenses/by/4.0/"
GEO_LICENSE = "VMS / Vilniaus planas reuse conditions. Credit source and retrieval date. " + GEO_TERMS


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write(path, b):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(b)
    Path(tmp.name).replace(path)


def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, indent=2).encode() + b"\n"


def valid_date(value, retrieved):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return False
        return date.fromisoformat(value) <= date.fromisoformat(retrieved[:10])
    except ValueError:
        return False


class Cache:
    def __init__(self, refresh):
        self.refresh = refresh
        self.entries = []
        CACHE.mkdir(parents=True, exist_ok=True)

    def get(self, name, url, license, *, form=None, project=None, timeout=90):
        meta_path = CACHE / (name + ".json")
        payload_path = CACHE / (name + ".gz")
        if not self.refresh and meta_path.exists() and payload_path.exists():
            meta = json.loads(meta_path.read_text())
            data = gzip.decompress(payload_path.read_bytes())
            assert meta["url"] == url and meta["form"] == form and digest(data) == meta["cache_sha256"], name
        else:
            print("Retrieving", name, flush=True)
            cmd = ["curl", "-fsSL", "--max-time", str(timeout), "--connect-timeout", "12"]
            if form is not None:
                cmd.extend(["--data", urlencode(form)])
            raw = subprocess.check_output([*cmd, url])
            data = project(raw) if project else raw
            meta = dict(id=name, url=url, form=form, method="POST" if form else "GET",
                        retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        bytes=len(raw), sha256=digest(raw), license=license,
                        cache_sha256=digest(data), cache_path=str(payload_path.relative_to(ROOT)),
                        cache_kind="redacted projection" if project else "original response")
            write(payload_path, gzip.compress(data, mtime=0))
            write(meta_path, encode(meta))
            time.sleep(.4)
        self.entries.append(meta)
        return data


def table_cells(raw):
    page = raw.decode("utf-8")
    table = re.search(r'<table\b[^>]*id="example1"[^>]*>(.*?)</table>', page, re.S)
    if not table:
        if 'id="forma1"' not in page:
            raise ValueError("Unrecognised VMVT response")
        return [], []
    def cleaned(s):
        return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", s)).split())
    headings = [cleaned(s) for s in re.findall(r"<th\b[^>]*>(.*?)</th>", table[1], re.S)]
    body = table[1].split("<tbody>")[1].split("</tbody>")[0]
    rows = [[cleaned(c) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", r, re.S)]
            for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, re.S)]
    if not all(len(row) == len(headings) for row in rows):
        raise ValueError("Inconsistent register table")
    return headings, rows


def category(code, descriptor):
    desc = descriptor.lower()
    # Ambiguous public catering codes include snack bars, schools and canteens.
    if re.search(r'valgykl|mokykl|lopšel|daržel|ligonin|institucin|darbuotoj|išvažiuoj|mobil|prekybos vieta', desc):
        return None
    if code == "56.10.0.R":
        return "restaurant"
    if re.match(r'^restoranas\b', desc):
        return "restaurant"
    if re.match(r'^kavinė\b', desc):
        return "cafe"
    return None


def redacted_list(raw):
    headings, rows = table_cells(raw)
    if not headings or len(headings) != 12 or "Adresas" != headings[7] or "išdavimo data" not in headings[9]:
        raise ValueError("Missing or changed public current-list table")
    out = []
    for row in rows:
        code = row[4].split(" ", 1)[0]
        if code not in GROUPS:
            raise ValueError("Unexpected activity code")
        key = digest(encode([row[8], row[9], row[10], row[7].casefold()])) if all(row[k] for k in (7,8,9,10)) else None
        out.append(dict(kind=category(code, row[3]), code=code, address=row[7], day=row[9], key=key))
    return encode(dict(headings=headings, rows=out))


def archive_summary(raw):
    headings, rows = table_cells(raw)
    return encode(dict(schema=headings, returned_rows=len(rows), result_table=bool(headings)))


def location(address):
    # Separate municipality and settlement explicitly; search matches other cities.
    parts = [p.strip() for p in address.split(",")]
    if len(parts) != 4 or parts[1] != "Vilniaus m. sav.":
        return None
    return parts[2], parts[3]


def norm(value):
    return re.sub(r"[\s.]+", "", unicodedata.normalize("NFC", value).casefold())


def address_key(place, street):
    # Drop a clearly delimited numeric apartment only. No nearest or fuzzy matches.
    building = re.sub(r"(?<=\d)-\d+[A-Za-z]?$|(?<=[A-Za-z])-\d+[A-Za-z]?$", "", street)
    return norm(place), norm(building)


def record_counts(rows, cutoff):
    categories = Counter()
    months = Counter()
    years = Counter()
    missing = Counter()
    key_set = set()
    broad = 0
    broad_with_address = 0
    repeated = 0
    complete_keys = 0
    source_rows = 0
    exact_rows = set()
    dated = 0
    eligible_address = 0
    strict_dates = []
    for row in rows:
        source_rows += 1
        exact_rows.add(tuple(row.values()))
        for k, v in row.items():
            missing[k] += not bool(v.strip())
        group = row["veikla"]
        categories[group] += 1
        if group not in {g[1] for g in GROUPS.values()}:
            continue
        broad += 1
        broad_with_address += bool(row["mt_adresas"])
        day = row["isdavimas"]
        if group == GROUPS["56.10.0.R"][1]:
            eligible_address += bool(row["mt_adresas"])
            if valid_date(day, cutoff):
                strict_dates.append(day)
        if valid_date(day, cutoff):
            dated += 1
            years[day[:4]] += 1
            months[day[:7]] += 1
        key = tuple(row[k] for k in ("paz_isdave", "paz_nr", "isdavimas"))
        if all(key):
            complete_keys += 1
            repeated += key in key_set
            key_set.add(key)
    return dict(rows=source_rows, columns=list(rows.fieldnames), missing=missing,
                projected_duplicate_rows=source_rows-len(exact_rows),
                categories=categories, broad_candidate_rows=broad, broad_with_address=broad_with_address,
                broad_valid_issue_dates=dated, broad_complete_certificate_keys=complete_keys,
                broad_distinct_certificate_keys=len(key_set), broad_repeat_keys=repeated,
                broad_raw_rows_by_issue_year=years, broad_raw_rows_by_issue_month=months,
                strict_restaurant_rows=categories[GROUPS["56.10.0.R"][1]],
                strict_valid_issue_dates=len(strict_dates), strict_nonempty_addresses=eligible_address,
                strict_date_range=[min(strict_dates), max(strict_dates)] if strict_dates else None,
                coordinate_fields=[], geocoded_target_rows=0)


def search_form(code):
    return dict(ORG_ID="", EVR_ID=GROUPS[code][0], SV_KODAS="", SV_PAVADINIMAS="",
                MT_PAVADINIMAS="", MT_ADRESAS="Vilniaus m. sav.", Submit="Ieškoti")


def address_lookup(cache):
    def get(query, name):
        return json.loads(cache.get(name, GEO+"?"+urlencode({"f":"json","where":"1=1",**query}), GEO_LICENSE))
    total = get(dict(returnCountOnly="true"), "address-count")["count"]
    lookup = defaultdict(set)
    offset = 0
    seen = set()
    while offset < total:
        fields = "OBJECTID,PAV,NAMO_NR,NAMO_R,GYV_PAV,KORPUSO_NR,X_KOORD,Y_KOORD,WGS_ILGUMA,WGS_PLATUM"
        query = dict(outFields=fields, returnGeometry="false", orderByFields="OBJECTID ASC",
                     resultRecordCount=10000, resultOffset=offset)
        features = get(query, "address-page-"+str(offset))["features"]
        if not features:
            raise ValueError("Incomplete municipal address download")
        for feature in features:
            a = feature["attributes"]
            oid = a['OBJECTID']
            if oid in seen:
                raise ValueError("Overlapping address pages")
            seen.add(oid)
            if not (a['GYV_PAV'] and a['PAV'] and a['NAMO_NR']) or a['KORPUSO_NR']:
                continue
            street = f"{a['PAV']} {a['NAMO_NR']}{a['NAMO_R'] or ''}"
            lon, lat = a["WGS_ILGUMA"], a["WGS_PLATUM"]
            if lon and lat and 24.9 < lon < 25.6 and 54.45 < lat < 54.95:
                lookup[(norm(a["GYV_PAV"]), norm(street))].add((a["Y_KOORD"], a["X_KOORD"], lon, lat))
        offset += len(features)
    if len(seen) != total:
        raise ValueError("Address count changed during paging")
    return lookup, total


def current_list(cache):
    snapshots = []
    schemas = []
    for group in GROUPS:
        reply = json.loads(cache.get("current-"+group, PUBLIC_LIST, REGISTER_LICENSE,
                                     form=search_form(group), project=redacted_list))
        if not all(r["code"] == group for r in reply["rows"]):
            raise ValueError("Search returned other primary activities")
        snapshots.extend(reply["rows"])
        schemas.append(reply["headings"])
    retrieved = max(e["retrieved"] for e in cache.entries if e["id"].startswith("current-"))
    lookup, count = address_lookup(cache)
    stats, outcomes, by_group, by_month, by_year, matches_per_year = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    cell_table = Counter()
    bounds = []
    seen = set()
    for rec in snapshots:
        stats["returned_rows"] += 1
        by_group[rec["code"]] += 1
        if not rec["kind"]:
            outcomes["scope ambiguous or excluded"] += 1
            continue
        if "Vilniaus m. sav." not in [p.strip() for p in rec["address"].split(",")]:
            outcomes["other municipality or missing municipality token"] += 1
            continue
        stats["eligible_city_rows"] += 1
        key = rec["key"]
        if key is None:
            outcomes["incomplete certificate key"] += 1
            continue
        if key in seen:
            outcomes["duplicate certificate at premises"] += 1
            continue
        seen.add(key)
        if not valid_date(rec["day"], retrieved):
            outcomes["invalid issue date"] += 1
            continue
        stats["eligible_unique_dated"] += 1
        day = rec["day"]
        by_month[day[:7]] += 1
        by_year[day[:4]] += 1
        place = location(rec["address"])
        if not place:
            outcomes["unparsed operating address"] += 1
            continue
        points = lookup.get(address_key(*place), set())
        if len(points) != 1:
            outcomes["unmatched address" if not points else "ambiguous address"] += 1
            continue
        x, y, lon, lat = next(iter(points))
        if not (550000 < x < 610000 and 6000000 < y < 6100000):
            raise ValueError("Unexpected LKS coordinates")
        cell_table[(x//500*500, y//500*500, day[:7], rec["kind"])] += 1
        bounds.append((lon,lat))
        matches_per_year[day[:4]] += 1
        outcomes["matched"] += 1
    assert sum(outcomes.values()) == len(snapshots)
    result = dict(retrieved=retrieved, schema=schemas[0], stats=stats, exclusive_row_outcomes=outcomes,
                  source_code_counts=by_group, city_unique_dated_by_issue_month=by_month,
                  city_unique_dated_by_issue_year=by_year, matched_by_issue_year=matches_per_year,
                  match_rate=round(outcomes["matched"]/stats["eligible_unique_dated"],5) if stats["eligible_unique_dated"] else None,
                  matched_wgs84_bounds=[min(x for x,y in bounds),min(y for x,y in bounds),
                                        max(x for x,y in bounds),max(y for x,y in bounds)] if bounds else None,
                  geocoder_rows=count)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["easting_500","northing_500","certificate_month","category","retained_certificate_count"])
    for key,n in sorted(cell_table.items()):
        writer.writerow([*key,n])
    write(ROOT/"data/processed/vmvt_current_certificate_cells.csv", out.getvalue().encode())
    return result
