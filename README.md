# Vilnius Tomorrow

A resident-facing map of how Vilnius's cafés and restaurants have changed, built for a Hostinger event.
The original aim was to forecast new café/restaurant registrations per 500 m square. **The mandatory data
audit failed** (no lawful public source gives a complete, geolocated, consistently dated history of new
establishments up to today), so **no forecast is published** and the site ships as an honest historical discovery map.
A separate retrospective experiment on the City of Vilnius alcohol-licence history (complete to February 2019) tests
whether the modelling approach would have worked in the past. It is reported in `reports/model_evaluation.md` and
summarised on the site as history only.

The site has three views:

- **Past**: 14 dated OpenStreetMap snapshots (1 January 2014 to 1 January 2026, and 1 December 2026) on the official city
  boundary and the national 500 m LKS-94 grid. The map can show venues, density per square, or change between
  any two snapshots. It also lists the squares with the biggest gains and the map turnover between snapshots.
- **Present**: the latest snapshot, prominently dated, with venue names. The *Register* layer adds an official
  cross-check: active café/restaurant premises in the VMVT food-business register, geocoded and aggregated.
- **Future**: disabled. It explains in plain language why no forecast is published.

Everything is static and self-hosted: no map tiles, fonts or scripts are fetched from third parties.

## Quick start

Requirements: macOS/Linux, Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22, ~4 GB free disk for a full rebuild,
and Google Chrome or Chromium for the smoke test. LightGBM on macOS also needs `brew install libomp`. Without it,
`ml/train.py` skips that one challenger model.

```bash
make setup          # .venv + pinned Python deps, npm ci in web/
make build          # typecheck + lint + static export to web/out (uses the committed data in web/public/data)
make serve          # http://localhost:4173
```

Development server: `npm --prefix web run dev` (http://localhost:3000).

### Full reproduction from sources

```bash
make geography      # official boundaries (Registrų centras), 500 m grid, offline base layer from OSM
make snapshots      # downloads 14 Geofabrik Lithuania extracts sequentially (~1.6 GB total, deleted after extraction)
make audit          # data audit + gate; writes reports/data_audit.{md,json}, web/public/data/{status,register}.json
make export         # web/public/data/{atlas,insights}.json + data/source_manifest.json
make test           # Python tests (geography, history, audit rules, leakage, personal data)
make build smoke    # production export + headless Chrome smoke test (desktop, mobile, missing-data state)
make figures        # presentation/figures/*.svg + facts.json from the exported data
make train         # retrospective backtest (~15–30 min on a laptop): reports/model_evaluation.{md,json}, models/retrospective/
```

`make all` runs the whole chain. Downloads are cached in `data/raw/` (gitignored) and verified by SHA-256 on reuse.

## Repository map

| Path | Contents |
|---|---|
| `AGENTS.md` | Project brief (authoritative scope) |
| `STATUS.md` | Final status: PASS/FAIL per stage, commands, blockers, artefacts |
| `DECISIONS.md` | Every non-routine decision and why |
| `reports/data_audit.md` / `.json` | Mandatory audit and gate decision (FAIL) with evidence |
| `reports/model_evaluation.md` / `.json` | Retrospective backtest: baselines vs Poisson GLM / CatBoost / LightGBM, release decision |
| `ml/` | `train.py` (panel, features, rolling-origin validation, test, bootstrap) and `report.py` |
| `models/retrospective/` | Trained retrospective models (not forecasts) |
| `reports/competitors.md`, `reports/context_sources.md` | Competitor scan; optional context sources probed |
| `data/source_manifest.json` | Provenance for every source and published file (URL, licence, retrieval time, hashes, schema) |
| `scripts/` | `geography.py`, `snapshots.py`, `audit.py`, `licence_history.py`, `export_atlas.py`, `manifest.py`, `figures.py` |
| `tests/` | pytest suite |
| `web/` | Next.js 16 + TypeScript + MapLibre GL static site; `smoke.mjs` browser test |
| `presentation/DEMO.md` | Talk track, figures, contingency plan |

## Data and licences

| Data | Source | Licence |
|---|---|---|
| Cafés/restaurants per snapshot, base map | © OpenStreetMap contributors via Geofabrik dated extracts | ODbL 1.0 |
| City and eldership boundaries | VĮ Registrų centras, Address Register (data.gov.lt 1345/1346) | CC BY 4.0 |
| Active café/restaurant premises (aggregates only) | VMVT food-business register (vmvt.lt/opendata, data.gov.lt 802) | CC BY 4.0 |
| Geocoding of register addresses | City of Vilnius open address points (zemelapiai.vplanas.lt) | Municipal reuse conditions (credit the source) |
| Historical alcohol licences 1997–2019 (retrospective test only) | City of Vilnius, [github.com/vilnius/licenses-and-permits](https://github.com/vilnius/licenses-and-permits), pinned commits | Published by the municipality; no licence file. Used for aggregate results only |

Personal data: the register lists sole traders by name. Operator names and company codes are never stored in the
cache or published; only counts per eldership and 500 m square are exported.

## Interpreting the numbers

- An OpenStreetMap count is a count of **mapped** venues. Increases mix real openings with volunteers catching up;
  decreases mix closures with clean-ups. Early years are less complete.
- The register shows premises **active** on a date. It is not a history of openings: records are replaced on re-registration,
  and closed premises disappear (see the survivorship analysis in `reports/data_audit.md`).
- No number on the site is a forecast, a business-quality rating or investment advice.

## Deployment (Hostinger or any static host) — not performed

The export in `web/out/` is a plain static site (HTML, JS, CSS, JSON/GeoJSON). No server runtime or database is needed.

1. `make build` (or `npm --prefix web run build`). Check that `web/out/index.html` and `web/out/data/` exist (~15 MB).
2. Hostinger hPanel → *Websites* → *File manager* (or SFTP) → upload the **contents** of `web/out/` into `public_html/`.
3. Optional `.htaccess` in `public_html/` for compression and caching:
   ```apache
   AddType application/geo+json .geojson
   <IfModule mod_deflate.c>
     AddOutputFilterByType DEFLATE text/html text/css application/javascript application/json application/geo+json
   </IfModule>
   <IfModule mod_expires.c>
     ExpiresActive On
     ExpiresByType application/javascript "access plus 1 year"
     ExpiresByType text/css "access plus 1 year"
     ExpiresByType application/json "access plus 1 hour"
     ExpiresByType application/geo+json "access plus 1 day"
   </IfModule>
   ```
4. Enable HTTPS (Hostinger free SSL) and open the domain; run through the checklist in `presentation/DEMO.md`.

Network requirements at runtime: none beyond the host itself (all assets are same-origin).

## Data refresh

- New OSM snapshot: add the edition to `EDITIONS` in `scripts/snapshots.py`, then `make snapshots export figures build`.
- Register cross-check: delete `data/raw/register/mtsr-*` and run `make audit export build`.
- Forecasting would become possible only with a complete establishment history up to the present (see “What would unblock forecasting”
  in `reports/data_audit.md`). Re-run `make audit`, then `make train`. The retrospective model is never published as a forecast.
