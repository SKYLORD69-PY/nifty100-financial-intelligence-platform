# Repo Setup Guide

How to turn the Sprint 1 delivery into a real GitHub repo, and where every
future sprint's files go. Meant to double as onboarding for Aman and
Jayanthi too — send them this file.

## 1. Check first: does a repo already exist?

Ask in your team channel before doing anything below. If Aman or Jayanthi
already created one:

```bash
git clone <repo-url>
cd <repo-name>
# unzip nifty100_sprint1.zip into this folder, overwriting nothing that
# already exists (there shouldn't be conflicts for a fresh Sprint 1)
git add -A
git status                     # sanity check — see step 3 below
git commit -m "[S1] feat: data ingestion & ETL pipeline, nifty100.db, DQ validation"
git push
```

Skip to **Section 3** for what goes where. Otherwise, keep reading.

## 2. Starting from scratch

**a. Unzip and enter the folder**
```bash
unzip nifty100_sprint1.zip -d nifty100-financial-intelligence-platform
cd nifty100-financial-intelligence-platform
```

**b. Python environment**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config/.env.template .env
```

**c. Confirm Sprint 1 still reproduces cleanly**
```bash
make load
make test
```
Expect: `92` companies, `0` FK violations, `46 passed`.

**d. Init git**
```bash
git init -b main
git config user.name "Your Name"
git config user.email "you@example.com"
```

**e. First commit** — stage everything, then actually read `git status`
before committing. `.env`, `__pycache__/`, `.venv/` should NOT appear;
`data/nifty100.db` and `output/*.csv` SHOULD (they're graded deliverables,
intentionally not gitignored — see the note in `.gitignore`).
```bash
git add -A
git status --short
git commit -m "[S1] feat: data ingestion & ETL pipeline, nifty100.db, DQ validation"
```

**f. Create the GitHub repo**

Web UI (simplest): github.com/new → name it
`nifty100-financial-intelligence-platform` → leave "Add a README" **unchecked**
(you already have one, checking it causes a merge conflict on first push) →
Create.

Or, one line, if you have `gh` installed and logged in:
```bash
gh repo create nifty100-financial-intelligence-platform --private --source=. --push
```

**g. Connect and push** (skip if you used `gh repo create` above)
```bash
git remote add origin https://github.com/<your-username>/nifty100-financial-intelligence-platform.git
git push -u origin main
```

**h. Add your teammates**
Repo → Settings → Collaborators and teams → add `amansharma4774` and
`jayanthivinay266` (or put the repo under a shared org if your program has
one).

## 3. Where every Sprint 1 file goes

You don't need to move anything — the zip already unpacks into the exact
layout below. This is just so you know what's what.

```
nifty100-financial-intelligence-platform/
├── data/
│   ├── raw/                    ← 7 core Excel files (companies, profitandloss,
│   │                             balancesheet, cashflow, analysis, documents,
│   │                             prosandcons) — read-only source
│   ├── supporting/             ← 5 supplementary Excel files (sectors,
│   │                             stock_prices, market_cap, financial_ratios,
│   │                             peer_groups) — read-only source
│   └── nifty100.db             ← D-01 deliverable
├── db/
│   └── schema.sql              ← 12-table schema, PK/FK, indexes
├── src/etl/
│   ├── normaliser.py           ← normalize_year(), normalize_ticker()
│   ├── validator.py            ← DQ-01…DQ-16
│   └── loader.py               ← orchestration entrypoint
├── tests/etl/
│   └── test_normalise.py       ← 46 pytest cases
├── notebooks/
│   └── exploratory_queries.sql ← D-04 deliverable, 10 queries
├── output/
│   ├── load_audit.csv          ← D-02 deliverable
│   └── validation_failures.csv ← D-03 deliverable
├── config/
│   └── .env.template
├── docs/
│   ├── Nifty100_Project_Document_FINAL.pdf   ← the spec itself, kept in-repo
│   └── sprints/
│       └── SPRINT1_SUMMARY.md  ← exit-criteria results, design decisions
├── requirements.txt
├── Makefile
├── README.md
└── .gitignore
```

## 4. Where future sprints land (already scaffolded, empty for now)

These folders exist in the zip with a `.gitkeep` placeholder so nobody has
to guess where their module's code goes:

| Sprint | Module | Path |
|---|---|---|
| 2 | Financial Ratio Engine | `src/etl/` gets a sibling — create `src/analytics/ratios.py`, `cagr.py`, `cashflow_kpis.py` |
| 2 | tests | `tests/kpi/` |
| 3 | Screener + Peer Comparison | `src/analytics/screener/engine.py`, `src/analytics/peer.py` |
| 4 | Dashboard | `src/dashboard/app.py` + `src/dashboard/pages/`, `src/dashboard/utils/` |
| 4 | Valuation | `src/analytics/` (add valuation logic alongside ratios) |
| 5 | Cash Flow Intelligence, NLP | `src/analytics/`, `src/nlp/parser.py`, `src/nlp/pros_cons_generator.py` |
| 5 | PDF Reports | `src/reports/tearsheet.py` etc. → output lands in `reports/tearsheets/`, `reports/sector/`, `reports/portfolio/`, `reports/radar_charts/` |
| 6 | Clustering | `src/analytics/clustering.py` |
| 6 | API | `src/api/main.py` + `src/api/routers/` |
| 6 | Tests | `tests/api/`, `tests/dq/` |
| every sprint | retro doc | `docs/sprints/SPRINT<N>_SUMMARY.md` |

## 5. Team workflow for 3 people

Given the doc's RACI already assigns one person per module per sprint,
lowest-friction setup that still avoids stepping on each other:

- `main` stays always-working — what gets demoed at each sprint review
- branch per person per sprint: `git checkout -b sprint2-ratios`
- PR into `main` once that sprint's exit criteria pass; a quick self- or
  peer-review before merging is enough, this isn't a place for heavy process
- `git pull --rebase origin main` before starting a session so conflicts
  surface early, not at the end of a sprint

If you'd rather just commit straight to `main` for speed, that's a fine
call for a project this size — just agree on it as a team so nobody's
caught off guard by a force-push or a conflict.

## 6. One thing to watch later, not now

`nifty100.db` is already ~1.5MB, and Sprint 5 adds 92 tearsheet PDFs + 92
radar chart PNGs as graded deliverables. GitHub's fine with that in
absolute terms (100MB per-file limit), but if the repo starts feeling slow
to clone, Git LFS is the standard fix:
```bash
git lfs track "*.pdf" "*.png" "*.db"
```
Not needed for Sprint 1 — just don't be surprised if it comes up in Sprint 5.
