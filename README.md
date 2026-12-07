# San Diego Permit Map (MVP)

See what actually happened with past City of San Diego permits (ADUs first):
a map with filters and a chat bar, all built on the City's open data.

- **Data:** [Approvals for development projects](https://data.sandiego.gov/datasets/development-permits/) (2024–2026) [City zoning](https://data.sandiego.gov/datasets/gis-zoning/), [community planning areas](https://data.sandiego.gov/datasets/gis-community-planning-districts/) and [neighborhoods](https://data.sandiego.gov/datasets/gis-police-neighborhoods/)
- **Stack:** Python pipeline + DuckDB (spatial) → FastAPI → Next.js + MapLibre. Chat goes through LiteLLM (Claude Haiku primary, Gemini Flash fallback).

> Informational only. Based on historical City data, not official permitting guidance.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Node 20+.

1. `git clone https://github.com/mcorn02/go-permit.git && cd go-permit`
2. `make setup`: creates the Python 3.11 venv and installs Python and web dependencies.
3. `make data`: downloads ~250 MB of City data into `data/raw/` and builds `data/permits.duckdb`, then prints a data-quality report.
4. `cp .env.example .env` and add `ANTHROPIC_API_KEY` and `GEMINI_API_KEY`. Only the chat needs them.
5. `make dev`: starts the API on http://127.0.0.1:8000 (docs at `/docs`) and the web app on http://localhost:3000.
6. Open http://localhost:3000.

If port 8000 is taken, run `make dev API_PORT=8010`. The web app follows automatically.

## Everyday commands

| Command | What it does |
|---|---|
| `make data` / `make data-refresh` | rebuild the database / re-download first |
| `make api`, `make web`, `make dev` | run the API, the web app, or both |
| `make check` | everything CI runs: ruff, pytest, eslint, tsc, vitest, next build |
| `make test` | Python tests only (synthetic fixture data, no downloads, no API keys) |

## How the numbers work

- One row per **approval** (permit). Approvals belong to **projects**. Stats are reported per project, because one project can include dozens of permits.
- `days_to_issue` = project created → first permit issued. Recent years look faster because slow projects haven't been issued yet.
- Statuses are grouped into issued / in progress / stalled or expired. There is no "denied" status in the data. "Stalled" means not issued within 365 days, or expired or cancelled without being issued.
- ADUs are identified by unit counts on the permit, or by building code 4333 plus ADU wording in the permit's own scope. Each permit records why it matched (`adu_match_reason`).
- Default scope is approvals created in 2024 or later.

## Chat

The model never answers from memory. Call 1 turns the question into a validated filter spec. The API runs the same queries as the map. Call 2 phrases only those numbers.

Prompts live in `api/chat/prompts/*_v1.md`. Every turn is logged to `chat_logs/*.jsonl` (gitignored) for building evals.
