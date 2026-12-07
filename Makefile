PY := .venv/bin/python
API_PORT ?= 8000

.PHONY: setup data data-refresh api web dev smoke lint fmt test check web-check

setup:            ## create venv + install Python deps
	uv venv .venv --python 3.11
	uv pip install --python $(PY) -r requirements.txt -r requirements-dev.txt
	cd web && npm ci

data:             ## download raw files (if missing) and build data/permits.duckdb
	$(PY) -m pipeline.download && $(PY) -m pipeline.build

data-refresh:     ## re-download everything, then rebuild
	$(PY) -m pipeline.download --refresh && $(PY) -m pipeline.build

api:              ## run the API on 127.0.0.1:$(API_PORT) with reload
	$(PY) -m uvicorn api.main:app --reload --host 127.0.0.1 --port $(API_PORT) --reload-exclude 'chat_logs/*' 

web:              ## run the Next.js dev server on :3000
	cd web && NEXT_PUBLIC_API_URL=$${NEXT_PUBLIC_API_URL:-http://127.0.0.1:$(API_PORT)} npm run dev

dev:              ## API + web together (Ctrl-C stops both)
	$(MAKE) -j2 api web

smoke: ## live chat smoke test against a running API (uses real model keys)
	$(PY) scripts/smoke_chat.py http://127.0.0.1:$(API_PORT)

lint:             ## ruff lint + format check
	$(PY) -m ruff check .
	$(PY) -m ruff format --check pipeline api tests scripts

fmt:              ## auto-fix lint + format
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format pipeline api tests scripts

test:             ## pytest against the synthetic fixture dataset (no downloads)
	$(PY) -m pytest -q

web-check:        ## web lint + typecheck + unit tests + production build
	cd web && npm run lint && npm run typecheck && npm test && npm run build

check: lint test web-check  ## everything CI runs
