# Nifty 100 Financial Intelligence Platform

Data analytics platform covering 92 Nifty 100 companies — ETL → SQLite → KPI engine → screener/scoring → dashboard → reports → API. Built sprint-by-sprint; this README grows with each sprint.

**Status: Sprint 3 (Screener & Peer Comparison) complete.** See `docs/sprints/` for exit-criteria results and design decisions per sprint, and `docs/SETUP.md` for how to get this into a GitHub repo and where each sprint's files go.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config/.env.template .env
```

## Sprint 1 — build the database

```bash
make load    # runs the ETL pipeline, writes data/nifty100.db + output/*.csv
make test    # runs the pytest suite (103 tests)
```

## Sprint 3 — screener + peer comparison

```bash
make screener  # composite scores, 6 presets, screener_output.xlsx, peer_comparison.xlsx, 91 radar charts
```

Explore the loaded data:

```bash
sqlite3 data/nifty100.db < notebooks/exploratory_queries.sql
```

## Project layout

```
data/raw/            7 core Excel files (read-only source)
data/supporting/     5 supplementary Excel files (read-only source)
data/nifty100.db     SQLite database — 14 tables (see db/schema.sql)
src/etl/             normaliser.py, validator.py, loader.py            [Sprint 1]
src/analytics/       ratios.py, cagr.py, cashflow_kpis.py, engine.py,
                      edge_case_review.py, universe.py, scoring.py,
                      peer.py, peer_excel_export.py, radar_charts.py   [Sprint 2-3]
src/screener/        engine.py, excel_export.py, run_sprint3.py        [Sprint 3]
src/nlp/             analysis.xlsx parser, pros/cons generator         [Sprint 5, scaffolded]
src/dashboard/       Streamlit app                                     [Sprint 4, scaffolded]
src/api/             FastAPI server                                    [Sprint 6, scaffolded]
src/reports/         PDF report generators                             [Sprint 5, scaffolded]
db/schema.sql        table definitions, PK/FK constraints, indexes
tests/etl/           unit tests for normaliser                         [Sprint 1]
tests/kpi/           unit tests for ratios/cagr/cashflow_kpis          [Sprint 2]
tests/dq/            unit tests for all 17 DQ rules                    [Sprint 3]
tests/api/           scaffolded, filled in when Sprint 6 lands
notebooks/           exploratory_queries.sql
output/              load_audit.csv, validation_failures.csv, capital_allocation.csv,
                      ratio_edge_cases.log, screener_output.xlsx, peer_comparison.xlsx
reports/radar_charts/ 91 company radar chart PNGs                      [Sprint 3]
reports/              tearsheets/, sector/, portfolio/                 [Sprint 5, scaffolded]
config/               .env.template, screener_config.yaml
docs/                 project spec PDF, SETUP.md, sprints/ retro docs
```

## Makefile targets

| Target | Status |
|---|---|
| `make load` | ✅ working |
| `make ratios` | ✅ working |
| `make screener` | ✅ working |
| `make test` | ✅ working |
| `make dashboard` | Sprint 4 |
| `make report` | Sprint 5 |
| `make api` | Sprint 6 |
