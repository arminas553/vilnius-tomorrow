"""Checks on the data audit: parsing rules, gate consistency and absence of personal data."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit import parse_address, premise_class, surname_key, valid_day  # noqa: E402

WEB = ROOT / "web/public/data"


@pytest.fixture(scope="module")
def report():
    return json.loads((ROOT / "reports/data_audit.json").read_text())


# ---------------------------------------------------------------- rules
@pytest.mark.parametrize("address, expected", [
    ("Vilniaus apskr., Vilniaus m. sav., Vilnius, Gedimino pr. 9", ("Vilnius", "Gedimino pr.", "9")),
    ("Vilniaus apskr., Vilniaus m. sav., Vilnius, Vilniaus g. 25-33", ("Vilnius", "Vilniaus g.", "25")),
    ("Vilniaus apskr., Vilniaus m. sav., Vilnius, Bazilijonų g. 3A-21", ("Vilnius", "Bazilijonų g.", "3A")),
    ("Vilnius, Trakų g. 2/Pylimo g. 24", ("Vilnius", "Trakų g.", "2")),
    ("Vilniaus apskr., Vilniaus m. sav., Grigiškių sen., Grigiškės, Vilniaus g. 75", ("Grigiškės", "Vilniaus g.", "75")),
    ("Vilniaus apskr., Vilniaus m. sav., Vilnius Mortos g. 14", ("Vilnius", "Mortos g.", "14")),
    ("Kauno apskr., Kauno m. sav., Kaunas, Vilniaus g. 1", None),        # other municipality
    ("Vilniaus apskr., Vilniaus m. sav., Vilnius, Savanorių pr.", None),   # no house number
    ("Vilnius, Neries upės krantinė, prie Balto tilto", None),
])
def test_parse_address(address, expected):
    assert parse_address(address) == expected


def test_surname_alias_key():
    assert surname_key("Vytauto Pociūno g.") == surname_key("V. Pociūno g.") == "pociūno|g"
    assert surname_key("Gedimino pr.") == "gedimino|pr"
    assert surname_key("Lukiškių aikštė") == "lukiškių|aikštė"


@pytest.mark.parametrize("name, kind", [
    ("restoranas GUACAMOLE", "restaurant"),
    ("restoranas, lauko kavinė sezono metu", "restaurant"),
    ("kavinė", "cafe"),
    ("kavinė-picerija", "cafe"),
    ("picerija", "other_catering"),
    ("vaistinė", None),                 # pharmacies are registered under café codes in fis.xml
    ("mokyklos valgykla", None),
    ("darbuotojų valgykla, kavinė", None),
])
def test_premise_classification(name, kind):
    assert premise_class(name)[0] == kind


def test_valid_day():
    assert valid_day("2020-02-29", "2026-12-02")
    assert not valid_day("2027-01-01", "2026-12-02")
    assert not valid_day("2019-13-01", "2026-12-02")
    assert not valid_day("", "2026-12-02")


# ---------------------------------------------------------------- gate consistency
def test_gate_matches_criteria(report):
    passed = all(c["pass"] for c in report["criteria"])
    assert report["decision"]["gate"] == ("PASS" if passed else "FAIL")


def test_status_file_matches_report(report):
    status = json.loads((WEB / "status.json").read_text())
    assert status["audit"]["gate"] == report["decision"]["gate"]
    if report["decision"]["gate"] == "FAIL":
        assert status["forecast"] is None
        # No forecast may be published when the gate fails. Retrospective models may exist, but only
        # under models/retrospective with an explicit not-a-forecast note.
        assert not list(WEB.glob("forecast*"))
        assert status["model"]["state"] in ("not_trained", "retrospective_only")
        models = ROOT / "models"
        if models.exists():
            assert {p.name for p in models.iterdir()} <= {"retrospective"}
            assert "Not forecasts" in (models / "retrospective/README.md").read_text()


def test_dates_and_geocoding_thresholds_reported(report):
    m = report["evidence"]["mtsr"]
    assert m["eligible"] > 1000
    assert sum(m["row_outcomes"].values()) == m["returned_rows"]
    assert sum(m["geocoding"].values()) == m["eligible"]
    assert 0 <= m["geocode_rate"] <= 1
    assert all(re.fullmatch(r"\d{4}", y) for y in m["by_issue_year"])


def test_survivorship_quantified(report):
    s = report["evidence"]["survivorship"]
    assert 0 < s["overall_record_survival"] < s["overall_address_survival"] <= 1


# ---------------------------------------------------------------- personal data
def test_cached_register_projections_hold_no_operator_names():
    for path in (ROOT / "data/raw/register").glob("mtsr-*.json"):
        meta = json.loads(path.read_text())
        assert "redacted" in meta["cache_kind"]
    for path in (ROOT / "data/raw/register").glob("fis-*.json"):
        assert "redacted" in json.loads(path.read_text())["cache_kind"]


def test_public_register_file_is_aggregate_only():
    reg = json.loads((WEB / "register.json").read_text())
    assert set(reg) == {"dates", "labels", "measure", "city", "eligible", "geocode_rate", "districts", "cells", "attribution"}
    for series in list(reg["cells"].values()) + list(reg["districts"].values()):
        assert len(series) == len(reg["dates"]) and all(isinstance(v, int) and v >= 0 for v in series)
    assert sum(sum(v[i] for v in reg["districts"].values()) for i in range(len(reg["dates"]))) == sum(reg["city"])
    text = (WEB / "register.json").read_text()
    assert not re.search(r"\bUAB\b|\bMB\b|\bIĮ\b|g\.\s*\d", text), "no operator names or street addresses"
