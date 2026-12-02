"""Checks on the published historical layer (OSM snapshots) and its derived insights."""
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_atlas import HOTSPOT_MIN_LATEST, hotspots, turnover  # noqa: E402
from snapshots import CACHE, EDITIONS, digest  # noqa: E402

WEB = ROOT / "web/public/data"


@pytest.fixture(scope="module")
def atlas():
    return json.loads((WEB / "atlas.json").read_text())


@pytest.fixture(scope="module")
def insights():
    return json.loads((WEB / "insights.json").read_text())


@pytest.fixture(scope="module")
def grid_ids():
    return {f["properties"]["id"] for f in json.loads((WEB / "grid.geojson").read_text())["features"]}


# ---------------------------------------------------------------- dates and provenance
def test_snapshot_dates_strictly_increasing_and_match_editions(atlas):
    dates = [s["date"] for s in atlas["snapshots"]]
    assert dates == sorted(dates) and len(set(dates)) == len(dates)
    assert [s["edition"] for s in atlas["snapshots"]] == list(EDITIONS)
    for s in atlas["snapshots"]:
        edition_day = datetime.strptime(s["edition"], "%y%m%d").date()
        # The extract's data date can precede its file label by at most a couple of days, never follow it.
        assert edition_day - timedelta(days=3) <= date.fromisoformat(s["date"]) <= edition_day


def test_no_future_data_in_any_snapshot():
    """Leakage guard: each snapshot's replication timestamp is not after its edition date."""
    for ed in EDITIONS:
        src = json.loads((CACHE / f"{ed}.source.json").read_text())
        assert digest(CACHE / f"{ed}.json") == src["extract_sha256"]
        if src["replication_timestamp"]:
            stamp = date.fromisoformat(src["replication_timestamp"][:10])
            assert stamp <= datetime.strptime(ed, "%y%m%d").date()


# ---------------------------------------------------------------- duplicates and boundaries
def test_no_duplicate_objects_within_a_snapshot(atlas):
    for s in atlas["snapshots"]:
        ids = [r[0] for r in s["rows"]]
        assert len(ids) == len(set(ids)), s["date"]


def test_rows_lie_in_the_municipal_grid(atlas, grid_ids):
    districts = {str(i) for i in range(1301, 1322)}
    for s in atlas["snapshots"]:
        for osm_id, kind, lon, lat, district, cell in s["rows"]:
            assert kind in ("cafe", "restaurant")
            assert cell in grid_ids
            assert district in districts, (s["date"], osm_id)
            assert 24.9 < lon < 25.6 and 54.5 < lat < 54.9


def test_public_rows_have_only_the_documented_fields(atlas):
    assert atlas["schema"] == ["osm_id", "category", "lon", "lat", "district", "cell"]
    assert all(len(r) == 6 for s in atlas["snapshots"] for r in s["rows"])
    latest = {r[0] for r in atlas["snapshots"][-1]["rows"]}
    assert set(atlas["present_names"]) <= latest, "names are published for the latest snapshot only"


# ---------------------------------------------------------------- zero counts and aggregation
def test_series_reconcile_with_rows(atlas, insights):
    for i, s in enumerate(atlas["snapshots"]):
        for kind in ("cafe", "restaurant"):
            n = sum(1 for r in s["rows"] if r[1] == kind)
            assert insights["city"][kind][i] == n
            assert sum(c[kind][i] for c in insights["cells"].values()) == n
            assert sum(d[kind][i] for d in insights["districts"].values()) == n


def test_every_cell_is_observed_and_absent_cells_mean_zero(atlas, insights, grid_ids):
    assert insights["cells_total"] == len(grid_ids)
    assert set(insights["cell_district"]) == grid_ids
    occupied = {r[5] for s in atlas["snapshots"] for r in s["rows"]}
    assert set(insights["cells"]) == occupied
    for cell, s in insights["cells"].items():
        assert len(s["cafe"]) == len(insights["dates"]) and min(s["cafe"] + s["restaurant"]) >= 0
    zero_cells = grid_ids - occupied
    assert zero_cells, "a city with no empty 500 m square would be suspicious"


def test_counts_for_a_date_use_only_that_snapshot(atlas, insights):
    """Leakage guard: recomputing cell counts from one snapshot alone reproduces the published series."""
    for i in (0, len(atlas["snapshots"]) // 2, len(atlas["snapshots"]) - 1):
        counts = {}
        for r in atlas["snapshots"][i]["rows"]:
            counts[r[5]] = counts.get(r[5], 0) + 1
        for cell, s in insights["cells"].items():
            assert s["cafe"][i] + s["restaurant"][i] == counts.get(cell, 0)


# ---------------------------------------------------------------- turnover and hotspots
def test_turnover_is_conserved(atlas, insights):
    assert insights["turnover"][0] is None
    for i in range(1, len(atlas["snapshots"])):
        t = insights["turnover"][i]
        prev, cur = len(atlas["snapshots"][i - 1]["rows"]), len(atlas["snapshots"][i]["rows"])
        assert t["continuing"] + t["added"] == cur
        assert t["continuing"] + t["removed"] == prev
        assert t["continuing"] == t["same_object"] + t["matched_by_position"]
        assert min(t["added"], t["removed"], t["continuing"]) >= 0


def test_turnover_on_synthetic_fixture():
    """SYNTHETIC FIXTURE (test only): a redraw within 25 m continues; a far move is remove+add."""
    prev = [["n1", "cafe", 25.0, 54.7, "1314", "A"], ["n2", "cafe", 25.01, 54.7, "1314", "A"],
            ["n3", "restaurant", 25.02, 54.7, "1314", "A"]]
    cur = [["n1", "restaurant", 25.0, 54.7, "1314", "A"],        # same object, category changed
           ["w9", "cafe", 25.0101, 54.7001, "1314", "A"],          # n2 redrawn as building ~13 m away
           ["n4", "cafe", 25.05, 54.7, "1314", "B"]]               # new; n3 removed
    t = turnover(prev, cur)
    assert t == {"continuing": 2, "same_object": 1, "matched_by_position": 1, "added": 1, "removed": 1}


def test_hotspot_rule(insights):
    dates = insights["dates"]
    for base, hs in insights["hotspots"].items():
        assert hs["to"] == dates[-1] and hs["from"] == base
        gains = [h["gain"] for h in hs["cells"]]
        assert gains == sorted(gains, reverse=True)
        for h in hs["cells"]:
            assert h["to"] >= HOTSPOT_MIN_LATEST and h["gain"] == h["to"] - h["from"] > 0
            s = insights["cells"][h["cell"]]
            i = dates.index(base)
            assert s["cafe"][i] + s["restaurant"][i] == h["from"]


def test_hotspots_on_synthetic_fixture():
    """SYNTHETIC FIXTURE (test only): minimum support and tie-breaking."""
    cells = {"E1N1": {"district": "x", "cafe": [0, 6], "restaurant": [0, 0]},   # +6
             "E2N2": {"district": "x", "cafe": [1, 4], "restaurant": [0, 0]},   # +3 but below support (4)
             "E3N3": {"district": "x", "cafe": [0, 3], "restaurant": [0, 3]},   # +6, same gain and total -> id order
             "E4N4": {"district": "x", "cafe": [9, 5], "restaurant": [0, 0]}}   # loss
    out = hotspots(cells, ["a", "b"], 0, 1)
    assert [h["cell"] for h in out["cells"]] == ["E1N1", "E3N3"]
    assert out["eligible"] == 2
