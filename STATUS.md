# Vilnius Tomorrow: status

_Last updated: 2026-12-02 by Claude Code. This session took over from an earlier Codex session._

## Final results

| Stage | Result | Evidence |
|---|---|---|
| Competitor scan | Done | `reports/competitors.md` |
| Data audit, current-forecast gate | **FAIL** | `reports/data_audit.md` §1–4, `reports/data_audit.json` |
| Data audit, retrospective gate (licence history 1997–2019) | **PASS** | `reports/data_audit.md` §5 |
| Model (retrospective backtest) | **Did not pass** the release heuristic. LightGBM test MAE was −0.3% against the best validation baseline (bootstrap 90% range −5.9% to +6.3%). **No forecast is released.** | `reports/model_evaluation.md` / `.json`, `models/retrospective/` |
| Frontend (historical discovery map, Future view locked with explanation) | **PASS** | `web/`; static export in `web/out/` |
| Python tests | **PASS** (52) | `make test` |
| Typecheck + lint | **PASS** | `make web-check` |
| Production build | **PASS** | `make build` |
| Browser smoke test (desktop, mobile, missing data) | **PASS** (25/25 on 2026-12-02, including the DEMO opening path) | `make smoke` |
| Presentation | Done | `presentation/DEMO.md`, `presentation/figures/` |

The site shows observed history only:
- 14 OpenStreetMap snapshots, 2014 to Dec 2026, on the official boundary and a 500 m LKS-94 grid.
- An aggregate cross-check against the VMVT register.
- A methodology dialog that summarises the retrospective model test as history.

## How to run

```bash
make setup                 # Python 3.12 venv (uv) + pinned deps + npm ci   (macOS: brew install libomp for LightGBM)
make build && make serve   # static site at http://localhost:4173 using the committed data
make test smoke            # Python tests + headless Chrome smoke test
```

To rebuild everything from the sources, run `make all`:
geography → snapshots (~1.6 GB of downloads, sequential) → audit → export → train (~11 min) → test → build → smoke.
`make figures` regenerates `presentation/figures/`.

## Artefacts present

- **Reports:** `reports/data_audit.{md,json}`, `reports/model_evaluation.{md,json}`, `reports/competitors.md`, `reports/context_sources.md`.
- **Provenance:** `data/source_manifest.json`, `data/geo_manifest.json`, `data/context_manifest.json`, `DECISIONS.md`.
- **Processed data:**
  - `data/processed/snapshots/` (14 editions)
  - `data/processed/licence_history.parquet`
  - `data/processed/retrospective_test_predictions.parquet`
- **Models:** `models/retrospective/`, holding CatBoost, LightGBM and GLM coefficients. These are not forecasts.
- **Web data:** `web/public/data/`:
  - `atlas.json`, `insights.json`, `register.json`
  - `status.json`, `model.json`
  - `grid.geojson`, `districts.geojson`, `context.geojson`
- **Presentation:** `presentation/DEMO.md` and `presentation/figures/`:
  - `01_coverage.svg`, `02_change_map.svg`, `03_survivorship.svg`, `04_hook_naujamiestis.svg`, `05_backtest.svg`
  - `facts.json`
  - site screenshots (`*.png`), including the Naujamiestis demo state and the methodology model table

## Unresolved blockers (outside this project's control)

- **No lawful, complete, addressed history of food-business premises after February 2019.** The VMVT list is active-only with
  resetting dates. The licence register on GitHub ends in 2019 (complete) and November 2020 (active-only). A current forecast
  needs one of the following:
  - dated VMVT snapshots with stable premises IDs;
  - resumed municipal licence exports;
  - an official open history of openings and closures.
- `licencijavimas.lt` was not scraped, because its terms forbid copying without written consent.
- Nothing has been deployed. Deployment to Hostinger is documented in `README.md` and needs the owner's approval and credentials.

## Decisions made in this session (details in DECISIONS.md)

- Corrected an earlier note: the VMVT list is not "frozen at 2019-12". The R and K codes end in December 2019 and continue as KR.
- Added the retrospective gate and backtest on the City of Vilnius licence history. Primary label: new premises at a building
  with no eligible licence start in the previous 3 years. It was chosen after profiling exposed a 2014 end-date clean-up artefact,
  and the choice is documented as post hoc.
- Kept the comparison against the baseline chosen on validation (the square's long-run mean), even though the 5-year-rate baseline
  scored best on the test year. Switching after seeing test results would be selection on test. The report states both.
- Installed `libomp` with Homebrew so LightGBM can load. `ml/train.py` skips LightGBM if it cannot.

## Resume instructions

All stages are complete. To refresh with new data, see README → Data refresh. If a future run is interrupted:
- `make train` is self-contained and rewrites its outputs.
- Snapshots and audit downloads are cached in `data/raw/`, so rerunning a stage reuses them.
