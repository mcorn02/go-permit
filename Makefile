PY := .venv/bin/python

.PHONY: setup data data-refresh api lint fmt test check

setup:            ## create venv + install Python deps
	uv venv .venv --python 3.11
	uv pip install --python $(PY) -r requirements.txt -r requirements-dev.txt

data:             ## download raw files (if missing) and build data/permits.duckdb
	$(PY) -m pipeline.download && $(PY) -m pipeline.build

data-refresh:     ## re-download everything, then rebuild
	$(PY) -m pipeline.download --refresh && $(PY) -m pipeline.build

api:              ## run the API on :8000 with reload
	$(PY) -m uvicorn api.main:app --reload --port 8000

lint:             ## ruff lint + format check
	$(PY) -m ruff check .
	$(PY) -m ruff format --check pipeline api tests

fmt:              ## auto-fix lint + format
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format pipeline api tests

test:             ## pytest against the synthetic fixture dataset (no downloads)
	$(PY) -m pytest -q

check: lint test  ## what CI runs
