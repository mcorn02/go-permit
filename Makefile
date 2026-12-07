PY := .venv/bin/python

.PHONY: setup data data-refresh

setup:            ## create venv + install Python deps
	uv venv .venv --python 3.11
	uv pip install --python $(PY) -r requirements.txt

data:             ## download raw files (if missing) and build data/permits.duckdb
	cd pipeline && ../$(PY) download.py && ../$(PY) build.py

data-refresh:     ## re-download everything, then rebuild
	cd pipeline && ../$(PY) download.py --refresh && ../$(PY) build.py
