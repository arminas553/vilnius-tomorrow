"""Checks on the published geographic frame (grid, elderships)."""
import json
import re
from pathlib import Path

import pytest
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web/public/data"
TO_METRES = Transformer.from_crs(4326, 3346, always_xy=True).transform


@pytest.fixture(scope="module")
def grid():
    return json.loads((WEB / "grid.geojson").read_text())["features"]


@pytest.fixture(scope="module")
def districts():
    return json.loads((WEB / "districts.geojson").read_text())["features"]


@pytest.fixture(scope="module")
def manifest():
    return json.loads((ROOT / "data/geo_manifest.json").read_text())


def test_cell_ids_unique_and_on_national_500m_lattice(grid):
    ids = [f["properties"]["id"] for f in grid]
    assert len(ids) == len(set(ids))
    for ident in ids:
        m = re.fullmatch(r"E(\d+)N(\d+)", ident)
        assert m, ident
        assert int(m[1]) % 500 == 0 and int(m[2]) % 500 == 0


def test_cells_lie_inside_their_lattice_square(grid):
    # Clipped geometry must stay within the 500 m square its id names.
    for f in grid[::37]:
        e, n = map(int, re.fullmatch(r"E(\d+)N(\d+)", f["properties"]["id"]).groups())
        geom = transform(TO_METRES, shape(f["geometry"]))
        w, s, ee, nn = geom.bounds
        assert w >= e - 1 and s >= n - 1 and ee <= e + 501 and nn <= n + 501


def test_grid_tiles_the_municipality(grid, manifest):
    total = sum(f["properties"]["area_m2"] for f in grid)
    assert abs(total - manifest["municipal_area_m2"]) / manifest["municipal_area_m2"] < 1e-6
    assert all(0 < f["properties"]["area_m2"] <= 250000.001 for f in grid)


def test_grid_inside_municipal_bounds(grid, manifest):
    w, s, e, n = manifest["municipal_bounds_wgs84"]
    for f in grid:
        x0, y0, x1, y1 = shape(f["geometry"]).bounds
        assert x0 >= w - 1e-6 and y0 >= s - 1e-6 and x1 <= e + 1e-6 and y1 <= n + 1e-6


def test_elderships_complete_and_named(districts):
    assert len(districts) == 21
    ids = {f["properties"]["id"] for f in districts}
    assert ids == {str(i) for i in range(1301, 1322)}
    for f in districts:
        p = f["properties"]
        # English label must be the stem of the official Lithuanian genitive name.
        assert p["official_name"].endswith("sen.")
        assert p["name"][:3].lower() == p["official_name"][:3].lower(), p
