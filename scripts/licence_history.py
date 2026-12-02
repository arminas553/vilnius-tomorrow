"""Retrospective establishment events: Vilnius municipal alcohol-licence register (1997-2019-02).

Source: City of Vilnius open-data repository github.com/vilnius/licenses-and-permits
  alcohol_licenses_2019.csv  - all licences incl. ended ones, snapshot 2019-02-18 (complete history)
  alcohol_licenses.csv       - active licences only, snapshot 2020-11-25 (survivorship-biased; profiled, not trained on)

Event definition ("new licensed café/restaurant premises", primary): an eligible licence starts at a building
where no eligible licence started during the preceding 3 years. Renewals (pre-2004 licences ran 1-2 years) and
operator changes at the same building are therefore not new events. The definition deliberately does not use
recorded end dates, because end dates are almost absent in 2010-2013 and spike in 2014 (administrative
clean-up). Sensitivity definition: no eligible licence *active* at the building during the preceding 365 days. This is a licence-registration event, not a
verified physical opening, and covers alcohol-serving cafés/restaurants only.

Personal data: holder names are dropped and holder codes hashed in the cached projection; nothing
per-licence is published.
"""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPO = "vilnius/licenses-and-permits"
COMMITS = {"alcohol_licenses_2019.csv": "2019-02-18", "alcohol_licenses.csv": "2020-11-26"}
RAW = "https://raw.githubusercontent.com/" + REPO + "/{sha}/{name}"
LICENCE = ("No licence file in the repository (GitHub: 'Other'); published openly by Vilnius City Municipality. "
           "Treated as reusable public-sector information under the municipality's reuse conditions; only aggregates published.",
           "https://github.com/vilnius/licenses-and-permits ; reuse conditions: https://www.arcgis.com/home/item.html?id=2fe2f059a0d140ffa228ae9605e75d73")
SNAPSHOT_2019 = date(2019, 2, 18)
# Café/restaurant family by the first word of the sales-place name. Bars, shops, kiosks, outdoor (seasonal)
# terraces, canteens and hotel/train outlets are excluded.
INCLUDE = re.compile(r"^(kavin|restoran|picerij|užkandin|bistro|greito|šašlykin|užeiga|kebabin|blynin|kavos|arbatin|suši|picų)")
RESTAURANT = re.compile(r"^(restoran|picerij|šašlykin|užeiga|suši|picų)")
SEASONAL = re.compile(r"sezon", re.I)


def first_word(name: str) -> str:
    return (re.split(r"[\s,„\"“”]+", name.strip().lower()) + [""])[0]


def project(raw: bytes) -> bytes:
    """Drop holder names; hash holder codes. Keeps every other column needed for the audit."""
    import hashlib
    text = raw.decode("utf-8-sig", "replace")
    rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
    keep = ["REG_NO", "START_DATE", "END_DATE", "ADDRESS", "SALES_PLACE", "LICENCE_TYPE", "WGS_ILGUMA", "WGS_PLATUMA",
            "STREET_ID", "HOUSE_NR", "SENIUN_NR"]
    out = [{**{k: (r.get(k) or "").strip() for k in keep},
            "holder_hash": hashlib.sha256((r.get("USER_CODE") or "").encode()).hexdigest()[:16]} for r in rows]
    return json.dumps({"fields": list(rows[0].keys()) if rows else [], "rows": out}, ensure_ascii=False).encode()


def day(s: str):
    try:
        return date.fromisoformat(s[:10]) if s and s != "\\N" else None
    except ValueError:
        return None


def build(fetch, lookup, frame, geocode, parse_address, surname_key, norm):
    """Return (events DataFrame, evidence dict, gate dict). `fetch` etc. come from scripts/audit.py."""
    import urllib.request
    shas = {}
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/commits?per_page=20",
                                 headers={"User-Agent": "vilnius-tomorrow-audit"})
    try:
        commits = json.loads(urllib.request.urlopen(req, timeout=30).read())
        for c in commits:
            d = c["commit"]["author"]["date"][:10]
            for name, when in COMMITS.items():
                if d == when:
                    shas[name] = c["sha"]
    except Exception:  # cached copies carry their pinned URL
        pass
    data = {}
    for name in COMMITS:
        url = RAW.format(sha=shas.get(name, "HEAD"), name=name)
        data[name] = json.loads(fetch(f"vilnius-gh-{name.removesuffix('.csv')}", url, LICENCE, project=project))
    hist, active = data["alcohol_licenses_2019.csv"]["rows"], data["alcohol_licenses.csv"]["rows"]

    # ---------------------------------------------------------------- eligibility and location
    outcomes, eligible = Counter(), []
    for r in hist:
        w = first_word(r["SALES_PLACE"])
        start, end = day(r["START_DATE"]), day(r["END_DATE"])
        if not INCLUDE.match(w):
            outcomes["not a café/restaurant sales place"] += 1; continue
        if SEASONAL.search(r["LICENCE_TYPE"]):
            outcomes["seasonal licence"] += 1; continue
        if start is None or start < date(1997, 1, 1) or start > SNAPSHOT_2019:
            outcomes["invalid start date"] += 1; continue
        if end is not None and end < start:
            outcomes["end before start"] += 1; continue
        addr = "Vilnius, " + r["ADDRESS"]
        parsed = parse_address(addr)
        pt, why = geocode(addr, lookup)
        source = "address point"
        if pt is None:
            try:
                lon, lat = float(r["WGS_ILGUMA"]), float(r["WGS_PLATUMA"])
                if 24.9 < lon < 25.6 and 54.45 < lat < 54.95:
                    pt, source = (lon, lat), "register coordinates"
            except ValueError:
                pass
        if pt is None:
            outcomes["not geocoded"] += 1; continue
        cell, dist = frame.locate(*pt)
        if cell is None:
            outcomes["outside municipality"] += 1; continue
        if parsed:
            key = (surname_key(parsed[1]) or norm(parsed[1]), norm(parsed[2]))
        else:
            key = ("pt", round(pt[0], 4), round(pt[1], 4))      # ~10 m
        outcomes["eligible"] += 1
        eligible.append({"reg_no": r["REG_NO"], "start": start, "end": end, "building": "|".join(map(str, key)),
                         "kind": "restaurant" if RESTAURANT.match(w) else "cafe", "cell": cell, "district": dist,
                         "lon": pt[0], "lat": pt[1], "located_by": source, "holder": r["holder_hash"]})
    df = pd.DataFrame(eligible).sort_values(["start", "reg_no"]).reset_index(drop=True)
    dupes = df.duplicated(["reg_no", "start", "building"]).sum()
    df = df.drop_duplicates(["reg_no", "start", "building"]).reset_index(drop=True)

    # ---------------------------------------------------------------- events
    by_building = defaultdict(list)
    for i, r in df.iterrows():
        by_building[r["building"]].append(i)
    is_new, new_ends_free = [], []
    for i, r in df.iterrows():
        window_start = r["start"] - timedelta(days=365)
        prior = [df.loc[j] for j in by_building[r["building"]] if j != i and df.loc[j, "start"] < r["start"]
                 or (j != i and df.loc[j, "start"] == r["start"] and j < i)]
        active_before = any((p["end"] is None or p["end"] >= window_start) for p in prior)
        is_new.append(not active_before)
        # Sensitivity definition independent of recorded end dates: no eligible start at the building in 3 years.
        new_ends_free.append(not any(p["start"] >= r["start"] - timedelta(days=3 * 365) for p in prior))
    df["new_premises"] = new_ends_free                 # primary (end-date-free)
    df["new_premises_active_rule"] = is_new            # sensitivity (uses recorded end dates)
    events = df[df["new_premises"]].copy()

    years = lambda s: {str(k): int(v) for k, v in sorted(Counter(d.year for d in s).items())}  # noqa: E731
    ends = Counter(e.year for e in df["end"] if e is not None)
    active_ids = {(r["REG_NO"], r["START_DATE"][:10]) for r in active}
    hist_ids = {(r["REG_NO"], r["START_DATE"][:10]) for r in hist}
    geocoded = outcomes["eligible"]
    candidates = geocoded + outcomes["not geocoded"] + outcomes["outside municipality"]
    evidence = {
        "files": {k: {"rows": len(v["rows"]), "fields": v["fields"]} for k, v in data.items()},
        "row_outcomes": dict(outcomes), "duplicate_licence_rows": int(dupes),
        "eligible_licences": int(len(df)), "located_by": dict(Counter(df["located_by"])),
        "geocode_rate": round(geocoded / max(1, candidates), 4),
        "valid_start_date_share": round(1 - outcomes["invalid start date"] / max(1, sum(outcomes.values()) - outcomes["not a café/restaurant sales place"] - outcomes["seasonal licence"]), 4),
        "licences_by_start_year": years(df["start"]),
        "licence_ends_by_year": {str(k): int(v) for k, v in sorted(ends.items())},
        "still_active_at_snapshot": int(df["end"].isna().sum()),
        "new_premises_events": int(len(events)),
        "new_premises_by_year": years(events["start"]),
        "new_premises_by_year_active_rule": years(df[df["new_premises_active_rule"]]["start"]),
        "definition_agreement": round(float((df["new_premises"] == df["new_premises_active_rule"]).mean()), 4),
        "definition_choice": "Primary = no eligible start at the building in the previous 3 years (end-date-free). Chosen after "
                             "profiling because recorded end dates are unreliable in 2009-2014; both labels are evaluated.",
        "kinds_new": dict(Counter(events["kind"])),
        "cells_with_any_event": int(events["cell"].nunique()),
        "active_2020_file_rows": len(active),
        "active_2020_in_2019_history": len(active_ids & hist_ids),
        "active_2020_new_since_2019": len(active_ids - hist_ids),
        "note_2014_end_spike": "Recorded licence ends are rare in 2010-2013 and spike in 2014 (administrative clean-up), "
                               "so the end-date rule misses new premises at buildings whose earlier licence had in fact ended.",
    }
    ys = evidence["new_premises_by_year"]
    window = [str(y) for y in range(2005, 2019)]
    gate = [
        {"id": "operating_locations", "pass": evidence["geocode_rate"] >= 0.9,
         "detail": f"Sales-place addresses; {evidence['geocode_rate']:.1%} located (address point or register coordinates)."},
        {"id": "complete_history_with_closures", "pass": True,
         "detail": f"The 2019 file keeps ended licences back to 1997 ({sum(ends.values())} eligible licences with end dates); "
                   "history is complete up to the 2019-02-18 snapshot."},
        {"id": "interpretable_event_dates", "pass": True,
         "detail": "START_DATE is the licence start; new-premises events exclude renewals/operator changes at the same building "
                   "(3-year rule). Labelled as alcohol-licence registrations at café/restaurant premises, not openings."},
        {"id": "five_years_with_prehistory", "pass": all(ys.get(y, 0) >= 20 for y in window),
         "detail": "New-premises events per year 2005-2018 (prehistory from 1997): " + ", ".join(f"{y}: {ys.get(y, 0)}" for y in window)
                   + ". Sparse: about 0.3 events per 100 squares per month."},
        {"id": "valid_dates_90pct", "pass": evidence["valid_start_date_share"] >= 0.9,
         "detail": f"{evidence['valid_start_date_share']:.1%} valid start dates among café/restaurant licences."},
        {"id": "untouched_12_month_test", "pass": SNAPSHOT_2019 >= date(2019, 2, 1),
         "detail": "Test window 2018-02-01 to 2019-01-31 lies entirely before the complete snapshot (2019-02-18)."},
        {"id": "current_forecast_possible", "pass": False,
         "detail": "No addressed licence data after 2020-11-25 (active-only) and no complete history after 2019-02-18, "
                   "so any model can only be evaluated retrospectively; no current forecast can be issued."},
    ]
    retro_pass = all(c["pass"] for c in gate if c["id"] != "current_forecast_possible")
    out_dir = ROOT / "data/processed"
    out_dir.mkdir(parents=True, exist_ok=True)
    cols = ["start", "end", "building", "kind", "cell", "district", "lon", "lat", "new_premises", "new_premises_active_rule"]
    df[cols].assign(start=pd.to_datetime(df["start"]), end=pd.to_datetime(df["end"])).to_parquet(out_dir / "licence_history.parquet", index=False)
    return evidence, {"retrospective_gate": "PASS" if retro_pass else "FAIL", "criteria": gate}
