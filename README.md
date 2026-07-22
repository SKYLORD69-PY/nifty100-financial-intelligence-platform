# Nifty 100 Financial Intelligence Platform

Data analytics platform covering 92 Nifty 100 companies — ETL → SQLite → KPI engine → screener/scoring → dashboard → reports → API. Built sprint-by-sprint; this README grows with each sprint.

**Status: Sprint 1 (Data Foundation & ETL) complete.** See `docs/sprints/SPRINT1_SUMMARY.md` for exit-criteria results and design decisions, and `docs/SETUP.md` for how to get this into a GitHub repo and where each sprint's files go.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config/.env.template .env
```

## Sprint 1 — build the database

```bash
make load    # runs the ETL pipeline, writes data/nifty100.db + output/*.csv
make ratios  # computes financial_ratios + output/capital_allocation.csv + edge-case log
make test    # runs the pytest suite (46 tests)
```

Explore the loaded data:

```bash
sqlite3 data/nifty100.db < notebooks/exploratory_queries.sql
```

## Project layout

```
data/raw/            7 core Excel files (read-only source)
data/supporting/     5 supplementary Excel files (read-only source)
data/nifty100.db     SQLite database — 12 tables (see db/schema.sql)
src/etl/             normaliser.py, validator.py, loader.py            [Sprint 1]
src/analytics/       ratios, cagr, screener, peer, clustering          [Sprint 2-6, scaffolded]
src/nlp/             analysis.xlsx parser, pros/cons generator         [Sprint 5, scaffolded]
src/dashboard/       Streamlit app                                     [Sprint 4, scaffolded]
src/api/             FastAPI server                                    [Sprint 6, scaffolded]
src/reports/         PDF report generators                             [Sprint 5, scaffolded]
db/schema.sql        table definitions, PK/FK constraints, indexes
tests/etl/           unit tests for normaliser                         [Sprint 1]
tests/kpi/ api/ dq/  scaffolded, filled in as each sprint lands
notebooks/           exploratory_queries.sql
output/              load_audit.csv, validation_failures.csv
reports/             tearsheets/, sector/, portfolio/, radar_charts/   [Sprint 5, scaffolded]
config/              .env.template
docs/                project spec PDF, SETUP.md, sprints/ retro docs
```

## Makefile targets

| Target | Status |
|---|---|
| `make load` | ✅ working |
| `make test` | ✅ working |
| `make ratios` | ✅ working |
| `make dashboard` | Sprint 4 |
| `make report` | Sprint 5 |
| `make api` | Sprint 6 |
