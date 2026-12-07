PY := .venv/bin/python

.PHONY: setup data data-refresh api web dev lint fmt test check web-check

setup:            ## create venv + install Python deps
	uv venv .venv --python 3.11
	uv pip install --python $(PY) -r requirements.txt -r requirements-dev.txt
	cd web && npm ci

data:             ## download raw files (if missing) and build data/permits.duckdb
	$(PY) -m pipeline.download && $(PY) -m pipeline.build

data-refresh:     ## re-download everything, then rebuild
	$(PY) -m pipeline.download --refresh && $(PY) -m pipeline.build

api:              ## run the API on :8000 with reload
	$(PY) -m uvicorn api.main:app --reload --port 8000

web:              ## run the Next.js dev server on :3000
	cd web && npm run dev

dev:              ## API + web together (Ctrl-C stops both)
	$(MAKE) -j2 api web

lint:             ## ruff lint + format check
	$(PY) -m ruff check .
	$(PY) -m ruff format --check pipeline api tests

fmt:              ## auto-fix lint + format
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format pipeline api tests

test:             ## pytest against the synthetic fixture dataset (no downloads)
	$(PY) -m pytest -q

web-check:        ## web lint + typecheck + unit tests + production build
	cd web && npm run lint && npm run typecheck && npm test && npm run build

check: lint test web-check  ## everything CI runs
