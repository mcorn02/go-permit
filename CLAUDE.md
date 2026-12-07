# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

San Diego Permit Map MVP: a map + filters + chat over City of San Diego open data (development permit approvals 2024–2026 + base zoning), focused on ADUs. Local only, no auth/deploy.

Stack: `pipeline/` (Python + DuckDB spatial) → `data/permits.duckdb` → `api/` (FastAPI, opens DuckDB read-only) → `web/` (Next.js App Router + MapLibre + Tailwind). Chat goes through LiteLLM `Router` (Claude Haiku primary, Gemini Flash fallback; models/keys from env). The LLM only turns questions into a Pydantic `FilterSpec`; answers are written from query results, never from model memory. Build order: data → pipeline → API → map → chat → smoke test. The user reviews each step before the next.

## Version control, CI and checkpoints (applies to the main agent AND every subagent)

Claude owns this repo (`github.com/mcorn02/go-permit`) and maintains its version control, CI and tests the way an owner would.

- **Commit at every checkpoint.** A checkpoint is: a build-order step finished, a pipeline/schema change verified, an endpoint or feature working with tests passing, or any point where you'd stop to show the user. Don't let verified work sit uncommitted. Subagents commit their own verified work before reporting back. Small, focused commits with messages that explain *why*.
- **Branching:** `main` is always green. Work on a branch per step or feature (`step-3-api`, `feat/...`, `fix/...`), push it, and open a PR with `gh pr create`. CI must pass before merge. Merge only when the user says so.
- **Before every commit:** `make lint test` passes. Never commit `data/`, `.env`, `*.duckdb`, chat logs, or the user's root-level CSV/GeoJSON downloads. Check `git status` first.
- **CI** (`.github/workflows/ci.yml`) runs ruff + pytest against a tiny synthetic fixture dataset; it never downloads real data. When you add a component (web, chat), extend CI in the same PR. When you change pipeline rules, add or adjust a fixture row and a test that pins the behavior.

## Commands

```bash
make setup          # uv venv (.venv, Python 3.11) + install requirements*.txt
make data           # download raw files if missing, then build data/permits.duckdb (~20s)
make data-refresh   # force re-download, then rebuild
make api            # uvicorn on 127.0.0.1:$API_PORT (default 8000) with reload; needs data/permits.duckdb
make web / dev      # Next.js dev server on :3000 / API + web together (make dev API_PORT=8010 to move the API)
make lint / fmt     # ruff check + format check / auto-fix
make test           # pytest on the synthetic fixture (never touches data/)
make web-check      # eslint + next typegen/tsc + vitest + next build
make check          # everything CI runs
.venv/bin/python -m pytest tests/test_api.py::test_stats_counts_projects_once -q   # single test
```

Everything runs from the repo root as packages (`python -m pipeline.build`, imports like `from pipeline.rollup import ...`). `pipeline.build.build(raw_dir, db_path)` builds from any raw dir. The tests use it to build a fixture DB. The API reads `PERMITS_DB` (default `data/permits.duckdb`).

Ad-hoc inspection: `.venv/bin/python -c "import duckdb; c=duckdb.connect('data/permits.duckdb', read_only=True); c.execute('load spatial'); ..."`. There is no duckdb CLI installed.

## Architecture

- `pipeline/sources.py`: all URLs and paths. The download URLs came from the dataset pages (seshat.datasd.org for approvals and neighborhoods, geo.sandag.org for zoning and community plans). Don't guess new ones; resolve them from the data.sandiego.gov dataset pages listed in its docstring.
- `pipeline/build.py`: linear script with tunable constants at the top (`STALLED_DAYS`, `COHORT_START_YEAR`, `ADU_ELIGIBLE_TYPES`, `ADU_COUNTED_CONFIDENCE`, `ZONE_NEAREST_MAX_DEG`, coordinate bbox). Steps: `load_raw` → `dedupe` → `build_permits` → `build_zoning` → `join_zones` → `build_aggregates` → `quality_report`. Builds into a temp file and atomically swaps it in. Outputs: `permits` (one row per approval), `zoning` (`geom` + `geom_simple`), and `agg_by_{zone_code,zone_family,approval_type,year}` (2024+ cohort; `appr_*` and `proj_*` columns).
- `pipeline/rollup.py`: **single source of truth for stats SQL**, used by both the pipeline views and the API. `metrics()` gives the aggregate expressions; `project_rollup()` collapses filtered approvals to one row per project.
- `api/filters.py`: the `PermitFilters` Pydantic model (query params for `/permits` and `/stats`, and the base for the chat `FilterSpec`). `where_clause()` turns it into parameterized SQL. It defaults to the 2024+ cohort (`include_pre_2024=false`) and rejects unknown params (`extra="forbid"` → 422).
- `api/stats.py`: `compute_stats()` returns `approvals`, `projects`, `by_year` (both levels) and `small_sample` (projects < 20). `/zone-at` and (later) chat reuse it.
- `api/main.py`: routes. `/permits` is capped at `MAX_PERMITS` (5000), returns `total` and `truncated`, and sends slim point properties. The popup fetches `/permits/{id}` for the full record. `/zone-at` mirrors the pipeline's join rule (contains, else nearest within ~50 m).
- `tests/fixture_data.py`: a synthetic raw dataset (real 54-col header, two square zones). Each row pins one rule, and comments say which. Expected values in the tests are derived by hand from these rows.

- `api/chat/`: `POST /chat`. `service.py` runs one turn: filter LLM → `parse_spec` (retry once with the validation error) → `places.resolve_place` (name matched against the City's neighborhood/community polygons via `api/locations.match_area`, else a geocoded address mapped to its zone, neighborhood and community) → `compute_stats` / `compute_grouped_stats` → answer LLM given only those numbers → JSONL log in `chat_logs/`. `llm.py` holds the LiteLLM Router (primary/fallback from env, no retries on auth/bad-request so failover is immediate). The rest of the code only sees the `LLMClient` protocol, and tests pass a fake. Prompts are versioned files under `api/chat/prompts/`: add a new `*_vN.md` rather than editing a prompt the logs already reference. `build_answer_context` shapes what the answer model sees (scope text, totals vs creation-year rows, shares dropped under a status filter, place names); each log entry's `unverified_numbers` lists answer figures not found in that context.
- `api/locations.py`: point → zone (`find_zone`) and named areas (`find_areas`), place name → areas (`match_area`, with a few nicknames), and plain-English zone labels (`ZONE_FAMILY_LABELS`). Users don't read zone codes: anywhere a zone is shown or said, pair it with its label and neighborhood.
- `web/` (Next.js 16 App Router, MapLibre 6, Tailwind 4): `App.tsx` owns the single `Filters` state shared by the filter panel, stats card, map and chat (chips are derived from it, so they always agree). Read `web/AGENTS.md`: this Next version differs from training data, and its docs are in `web/node_modules/next/dist/docs/`.

**Stats are always reported per approval AND per project.** One project can have dozens of ADU building permits, so approval counts overweight big projects. Project rollup: issued if any matching approval issued; else in_progress if any in progress; else stalled_or_expired. `days_to_issue` = time to the project's *first* issued approval. Prefer project numbers in UI and chat copy.

## Data facts that drive the design (verified against real files)

- CSV headers are UPPER_SNAKE and differ from the published dictionary (which belongs to a different "set2" dataset). Build from real headers. All 9 approval CSVs share one 54-column header.
- **Files are snapshots taken at different times.** The same `APPROVAL_ID` can appear in several created/issued/closed files with different status/dates, and occasionally twice in one file with `PROJECT_ID` null in one copy. Dedup order: non-null project → latest close date → latest expire date → closed > issued > created → newer file year. The 2024 files stopped updating in May 2026.
- About 52% of raw approvals have no project (traffic control, no-plan MEP, solar SB 379, noise). They are **dropped**: `permits` holds only approvals with a `project_id`.
- `PROJECT_TYPE` is a category (~25 values), not ministerial/discretionary. `project_kind` is derived: `'Discretionary Project'` → discretionary, else ministerial. `processing_code` 'undefined' → NULL.
- **One project = many approvals.** ADU unit counts sit only on the main building permit (Combination Building Permit / Building Permit / some discretionary types). The plumbing, mechanical, electrical and fire sub-permits share the project's scope text. Big projects can have 30+ ADU building permits, so report `n_adu_projects` alongside approval counts.
- `is_adu` uses `adu_confidence`: high = ADU/JADU count > 0; medium = BC code 4333 + ADU text in the approval's *own* scope on an eligible type; low = text-only or BC-only (audited as mostly false positives, **not counted**). `adu_match_reason` lists the signals that fired. There is no structured detached/attached field: `scope_mentions_detached` is a text heuristic.
- No "denied" status exists. `status_group`: issued (has issue date) / stalled_or_expired (dead status without issue, or not issued more than `STALLED_DAYS` after project create, measured to `data_as_of`) / in_progress.
- `days_to_issue` = approval issue − project create; NULL when the issue date precedes the create date (877 rows). Raw data reaches back to 2002 via the issued/closed files. Default analysis is the 2024+ cohort (`NOT pre_2024_cohort`). Comparing medians across create-year cohorts is distorted by right-censoring: recent cohorts only include the permits that were issued fast.
- Coordinates: longitudes missing their minus sign are flipped (`coord_status='fixed_sign'`); out-of-bounds/missing → `geom` NULL (kept for stats). Zone join: point-in-polygon (smallest polygon wins), else nearest zone within ~50 m (street right-of-way is unzoned) → `zone_join_method`. About 1.4k stay unjoined (Port tidelands, outside city zoning).
- Named places: `neighborhood` (City police-neighborhood polygons, everyday names like "University City") and `community` (community planning areas, e.g. "University"). Same join rule as zones; ~99.8% of located permits get both. Display names are title-cased from upper-case source names (`area_display_name`; "MID-CITY:CITY HEIGHTS" → "City Heights (Mid-City)"). The two GeoJSONs tag lon/lat with different CRS ids, so `build_areas` drops the tag.
- Questions filtered by issue date ("issued in 2025") include projects created before 2024 (`include_pre_2024` forced on in chat): the population is defined by when permits were issued.
- `zone_family` = alphabetic prefix of the zone code (RS, RM, CC, … plus planned districts like CVPD, LJPD).

## Gotchas found the hard way

- MapLibre 6 must load through `next/dynamic({ ssr: false })`. Its worker is located via `import.meta.url`, which breaks once bundled, so `web/scripts/copy-maplibre-worker.mjs` (postinstall) copies it to `public/` and `MapView` calls `setWorkerUrl`.
- `tsc` needs Next's generated route types (`LayoutProps`): `npm run typecheck` runs `next typegen` first. CI has no `.next/`.
- The user runs an unrelated `python -m http.server 8000` on `*:8000` (IPv6, dual-stack). The web client targets `127.0.0.1:8000` explicitly. When uvicorn isn't up, those requests hit that server and return HTML 404s. Don't kill it.
- Claude Haiku 5.5 rejects `temperature=0`, so chat calls don't set temperature.
- Headless Chrome `--virtual-time-budget` screenshots never show MapLibre's GeoJSON layers (worker work doesn't advance), so verify UI with real-time waits (CDP).

## Conventions from the spec

- All API SQL parameterized; DuckDB opened read-only by the API.
- Prompts live in versioned files (`api/chat/prompts/filter_v1.md`, `answer_v1.md`); log every chat turn (incl. prompt version, model, fallback used, latency, tokens) to `chat_logs/*.jsonl`.
- Chat answers must flag small samples (n < 20) and must not invent delay reasons (no plan-review comment data yet).
- Future sources (County permits, HCD APR, overlays, cycle issues) should slot in as new pipeline steps/tables. Don't hard-code around their absence.
- If the data contradicts an assumption, stop and tell the user rather than silently working around it.
- `data/`, `.env`, `*.duckdb`, chat logs are gitignored. The root-level CSV/GeoJSON files are the user's own manual downloads. Leave them alone (the pipeline uses `data/raw/`).
