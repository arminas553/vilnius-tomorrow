# Vilnius Tomorrow — reproducible pipeline. Run `make all` from a clean checkout.
PY      ?= .venv/bin/python
NPM     ?= npm --prefix web

.PHONY: all setup geography snapshots audit export train predict figures test web-check build smoke serve clean-web

all: setup geography snapshots audit export train test build smoke

setup:                 ## Python 3.12 venv + pinned deps, web deps
	test -x $(PY) || uv venv --python 3.12 .venv
	uv pip install --python $(PY) -r requirements.txt
	$(NPM) ci

geography:             ## Official boundaries + 500 m EPSG:3346 grid + offline base layer
	$(PY) scripts/geography.py

snapshots:             ## Dated OSM extracts 2014-2026 (downloads ~1.6 GB sequentially, keeps only the latest PBF)
	$(PY) scripts/snapshots.py

audit:                 ## Data audit + forecasting gate (writes reports/data_audit.*, status.json, register.json)
	$(PY) scripts/audit.py
	$(PY) scripts/manifest.py

export: ## Join snapshots to the grid; publish atlas.json + insights.json
	$(PY) scripts/export_atlas.py
	$(PY) scripts/manifest.py

train:                 ## Retrospective backtest (needs the retrospective gate PASS); never publishes a forecast
	mkdir -p logs
	cd ml && $(abspath $(PY)) train.py > ../logs/train.log 2>&1 || (tail -30 ../logs/train.log; exit 1)
	tail -25 logs/train.log
	cd ml && $(abspath $(PY)) predict.py --check
	$(PY) scripts/figures.py

predict:               ## Inference from the saved retrospective models at the latest supported cutoff (2019-02-01; historical, not current)
	cd ml && $(abspath $(PY)) predict.py $(if $(ASOF),--asof $(ASOF),)

test:                  ## Python data tests
	$(PY) -m pytest -q

web-check:             ## Typecheck + lint
	$(NPM) run typecheck
	$(NPM) run lint

build: web-check       ## Static production export -> web/out
	$(NPM) run build

smoke:                 ## Headless Chrome smoke test of web/out (desktop + mobile)
	$(NPM) run smoke

serve:                 ## Serve the production export locally on http://localhost:4173
	$(PY) -m http.server 4173 --directory web/out

figures:               ## Presentation figures from real outputs
	$(PY) scripts/figures.py

clean-web:
	rm -rf web/.next web/out
