# Decisions

Each entry: decision, then the reason. Newest last.

## Scope and delivery
- **Static local export with self-hosted geography.** Next.js `output: "export"`; every map layer is served from `web/public/data`; no third-party tiles, fonts or trackers. Works offline at the venue and on any static host (Hostinger shared hosting included).
- **Preserve Lithuanian place names**; English labels for eldership names use the stem of the official name (e.g. Žirmūnai for "Žirmūnų sen.").

## Data audit and gate
- **Audit establishment evidence before any training.** Implemented in `scripts/audit.py`; results in `reports/data_audit.{md,json}`.
- **Gate: FAIL (2026-12-02).** The only source with premises locations (VMVT current list) is active-only, its date is the current certificate/order date that resets on re-registration, codes changed (R/K → KR) in 2019–2020, and the archive returns no data. Only ~29% of registrations listed in the ~May 2018 snapshot are still listed unchanged today, although ~80% of their buildings still host a café/restaurant. Labels built from these dates would measure re-registration churn and survivorship, not new establishments.
- **No current forecast.** AGENTS.md forbids training on active-only histories with unresolvable survivorship bias or dates of unknown meaning, and no complete addressed history exists after February 2019. The Future view is disabled with an explanation; no synthetic or proxy labels are used.
- **Alcohol licences (LIS), company register (JAR), Sodra:** dated but without premises addresses → descriptive context only; not used in the product.
- **licencijavimas.lt not scraped:** its terms forbid copying without written consent of Registrų centras.
- **VMVT reuse terms:** data.gov.lt dataset 802 lists the current list (vmvt.lt/opendata/mtsr) under CC BY 4.0. Operator names (sole traders are natural persons) are never cached or published; only redacted projections are stored and only aggregate counts are published.
- **Café/restaurant definition (register):** main activity 56.10.0.R, 56.10.0.K, 56.10.0.KR, 56.0.0.SK (fis.xml: 56.10.0 with activity "Restoranų veikla" or "Kavinių, užkandinių veikla"); premises whose own name indicates non-public/non-café use (pharmacy, school, canteen, mobile unit, etc.) are excluded by a documented regex.
- **Geocoding:** exact match on settlement + street + house number(+letter) against the City of Vilnius open address points (reuse allowed with credit). A deterministic given-name-abbreviation alias ("Vytauto Pociūno g." ↔ "V. Pociūno g.") is used only where it identifies exactly one street. No fuzzy matching. Flats/units are dropped; corner addresses use the first street.
- **Register used descriptively only:** active premises at three dates (2017-07-21 Wayback capture of fis.xml, ~2018-05 frozen fis.xml, 2026-12-02 current list) are published as aggregate counts per eldership/500 m square to cross-check OpenStreetMap coverage. These are stocks of active premises, not events.

## Retrospective experiment (history only, never published as a forecast)
- **A second, separate gate.** The City of Vilnius publishes its historical alcohol-licence register on GitHub (`vilnius/licenses-and-permits`, files pinned by commit SHA in `scripts/licence_history.py`). It holds every licence with its premises address, start date and end date, including closed ones, up to 2019-02-18, so it does not suffer the active-only survivorship problem. The repository has no licence file. It is treated as public-sector information that the municipality published for reuse. Only aggregate results are shown. Raw files stay in `data/raw/` (gitignored), and no operator names are published.
- **Scope of the label.** Only alcohol-licensed cafés and restaurants are covered, selected by premises-type keywords (kavinė, restoranas, picerija, …). Seasonal licences are excluded. This is a subset of all cafés and restaurants, and the reports say so.
- **Primary label (end-date-free):** a *new premises* event is an eligible licence starting at a building where no eligible licence started in the previous 3 years. This label was chosen *after profiling*, because recorded end dates carry a 2014 clean-up artefact (bulk end dates). The end-date rule ("no eligible licence active in the previous 365 days") is kept as a reported sensitivity label. The two labels agree on 83.6% of licences.
- **Retrospective gate PASS** with at least 20 events per year and at least 90% located licences (`reports/data_audit.md` §5). The threshold was likewise set after profiling and is documented as such.
- **Design (fixed before the test run):**
  - Monthly as-of panel, 2005-01 to 2018-02, with zero rows kept.
  - Features use only events before the as-of date. Recorded end dates are never features.
  - Rolling-origin validation at February 2014–2017, purging any training row whose 12-month target window overlaps the fold.
  - One untouched test as-of 2018-02-01, with outcomes to 2019-01-31.
  - Models compared: last-12-months, five-year-rate and cell-mean baselines; L2 Poisson regression; CatBoost Poisson; LightGBM Poisson.
  - Bounded grids, tuned on validation Poisson deviance and ranked on validation MAE. Resolution (500 m or 1 km) chosen on validation only.
  - Hotspots for Precision@K: cells with ≥1 event if those are ≤5% of cells, otherwise the top 5% by count with ties included.
  - Uncertainty: Poisson predictive-interval coverage, plus a spatial block bootstrap over 2 km blocks.
- **Heuristic for "credible improvement":** at least 5% lower test MAE than the best baseline (chosen on validation), with the bootstrap 5th percentile above zero. Whatever the outcome, nothing is released as a forecast: a model fitted on 2005–2018 cannot describe 2027, and no current addressed history exists to apply it to.
- **Outcome (2026-12-02): heuristic not met.**
  - 500 m was chosen on validation. The 1 km grid was worse for every model relative to baselines.
  - LightGBM was selected on validation. On the test year its MAE was −0.3% against the square's long-run-mean baseline, with a bootstrap 90% range of −5.9% to +6.3%.
  - It ranked event squares slightly better (20 vs 18 of 40) and had lower Poisson deviance. It under-predicted the citywide total.
  - The 5-year-rate baseline had the best test MAE. The comparison was not switched after seeing the test results.
  - The site describes the experiment only as history.
- **LightGBM** needs the OpenMP runtime on macOS. It was installed on the development machine with `brew install libomp`. `ml/train.py` skips LightGBM with a warning when it cannot load.

## Historical layer (OpenStreetMap)
- **Every 1 January Geofabrik extract 2014–2026 plus the 2026-12-01 extract** (14 snapshots) on one fixed official city frame. Descriptive only: a count measures map objects; omissions and later catch-up mapping are expected, especially in early years.
- **Count eligible OSM nodes and closed ways** (`amenity=cafe|restaurant`, excluding `access=no/private`, `disused=yes`, `abandoned=yes`); a way is placed at an interior representative point. No edit date is used as an event label.
- **Map turnover:** a venue continues between consecutive snapshots if the same OSM object exists or an unmatched earlier venue is within 25 m (absorbs node→building redraws). Category changes count as continuing.
- **Biggest gains rule:** absolute gain in mapped venues per 500 m square between two snapshots; the later count must be ≥5 (minimum support, avoids percentages from tiny bases); ties by later count then cell id; top 10. Labelled as observed map change, never a forecast or quality rating.
- **Venue names** come from the OSM `name` tag for the latest snapshot only (public business names; no personal fields).
- **Delete historical national PBFs after hashing and extraction** to fit the disk budget; keep only the latest PBF.

## Frontend
- **Dark, map-first UI**, colour palettes validated with the dataviz validator on the map surface `#1c2a32`: cafés `#e76624`, restaurants `#00a888` (CVD ΔE 12.8); density uses a single-hue teal ramp (monotone, passes ordinal checks); change uses a blue↔orange diverging scale with a grey midpoint.
- **No glyph server:** district labels are HTML markers; no road-name text layer.
- **Charts are hand-built SVG** (Recharts not needed): stacked columns with hover/focus tooltip, a table view and keyboard-operable columns.
