"""Assemble data/source_manifest.json: one provenance record per source and per published file."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "web/public/data"


def load(rel):
    p = ROOT / rel
    return json.loads(p.read_text()) if p.exists() else None


def sha_file(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    sources = []
    geo = load("data/geo_manifest.json")
    for s in geo["sources"]:
        sources.append({"group": "geography", "name": s["name"], "provider": s.get("provider"), "url": s.get("url"),
                        "catalogue": s.get("catalogue"), "licence": s.get("licence"), "retrieved": s.get("retrieved"),
                        "rows": s.get("rows"), "schema": s.get("fields"), "sha256": s.get("cache_sha256") or s.get("sha256"),
                        "use": "published (boundaries, grid frame, base map)"})
    osm = load("data/osm_manifest.json")
    if osm:
        for s in osm["sources"]:
            sources.append({"group": "history", "name": f"OpenStreetMap Lithuania extract {s['edition']}", "provider": "Geofabrik GmbH / OpenStreetMap contributors",
                            "url": s["url"], "licence": s["license"], "licence_url": s["license_url"], "retrieved": s["retrieved_utc"],
                            "data_timestamp": s["replication_timestamp"] or s["edition_date"], "bytes": s["bytes"], "sha256": s["raw_sha256"],
                            "extract_sha256": s["extract_sha256"], "schema": s["schema"], "rows": s["bbox_records"],
                            "use": "published (mapped cafés/restaurants per snapshot)"})
    audit = load("reports/data_audit.json")
    if audit:
        pages = [s for s in audit["sources"] if s["id"].startswith("address-points-")]
        for s in audit["sources"]:
            if s in pages:
                continue
            use = {"mtsr": "audit + published as aggregate counts", "fis": "audit + published as aggregate counts",
                   "vmvt-api": "audit only", "lis": "audit only", "amtsr": "audit only (no data returned)",
                   "vilnius-gh": "retrospective gate + backtest (aggregate results only)"}
            sources.append({"group": "audit", "name": s["id"], "url": s["url"], "method": s["method"], "form": s["form"],
                            "licence": s["licence"], "licence_source": s["licence_source"], "retrieved": s["retrieved_utc"],
                            "bytes": s["bytes"], "sha256": s["sha256"], "cache": s["cache_path"], "cache_kind": s["cache_kind"],
                            "use": next((v for k, v in use.items() if s["id"].startswith(k)), "audit")})
        if pages:
            combined = hashlib.sha256("".join(p["sha256"] for p in sorted(pages, key=lambda p: p["id"])).encode()).hexdigest()
            sources.append({"group": "audit", "name": "Vilnius address points (geocoder)", "url": pages[0]["url"].split("?")[0],
                            "licence": pages[0]["licence"], "licence_source": pages[0]["licence_source"],
                            "retrieved": max(p["retrieved_utc"] for p in pages), "requests": len(pages),
                            "bytes": sum(p["bytes"] for p in pages), "sha256_of_page_hashes": combined,
                            "use": "geocoding register addresses (not published)"})
    ctx = load("data/context_manifest.json")
    if ctx:
        for p in ctx["probes"]:
            sources.append({"group": "context (probed, not used)", "name": p["id"], "url": p["url"], "provider": p.get("publisher"),
                            "licence": p.get("licence"), "retrieved": p.get("retrieved_at"), "bytes": p.get("bytes"),
                            "sha256": p.get("sha256"), "schema": p.get("sample_fields"), "use": p.get("use")})
    outputs = []
    for f in sorted(PUBLIC.iterdir()):
        if f.is_file():
            outputs.append({"path": str(f.relative_to(ROOT)), "bytes": f.stat().st_size, "sha256": sha_file(f)})
    artefacts = []
    for pattern in ("models/retrospective/*", "reports/model_evaluation.*", "data/processed/licence_history.parquet",
                    "data/processed/retrospective_test_predictions.parquet"):
        for f in sorted(ROOT.glob(pattern)):
            artefacts.append({"path": str(f.relative_to(ROOT)), "bytes": f.stat().st_size, "sha256": sha_file(f)})
    manifest = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "note": "Raw downloads live in data/raw (gitignored). Register caches are redacted projections.",
                "sources": sources, "published_files": outputs, "model_artefacts": artefacts}
    (ROOT / "data/source_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(sources)} sources, {len(outputs)} published files")


if __name__ == "__main__":
    main()
