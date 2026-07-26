# Sprint 1 — Data Foundation & ETL — Summary

Sprint dates: Day 01–07 · Due 16 Jul 2026 · Module 1 (Data Ingestion & ETL)

## Exit criteria — all pass

| # | Criterion | Result |
|---|---|---|
| 1 | `SELECT COUNT(*) FROM companies` = 92 | ✅ 92 |
| 2 | `PRAGMA foreign_key_check` → 0 rows | ✅ 0 |
| 3 | `load_audit.csv` → zero unresolved CRITICAL rejections | ✅ all CRITICAL rows were caught, logged, and excluded before commit |
| 4 | 35+ ETL unit tests pass | ✅ 46/46 (27 year cases, 17 ticker cases, 2 count-guard tests) |
| 5 | Manual review: 5 companies correct | ✅ see below |
| 6 | Sprint review signed off | ⬜ pending your review |

## What got built

- `src/etl/normaliser.py` — `normalize_year()`, `normalize_ticker()`
- `src/etl/validator.py` — all 16 DQ rules (DQ-01…DQ-16)
- `src/etl/loader.py` — orchestrates read → normalise → validate → SQLite
- `db/schema.sql` — 12-table schema, PK/FK constraints, indexes
- `tests/etl/test_normalise.py` — 46 pytest cases
- `notebooks/exploratory_queries.sql` — 10 queries, all verified against the live DB
- `data/nifty100.db`, `output/load_audit.csv`, `output/validation_failures.csv`

## Load results

12,109 rows loaded across 12 tables. 750 CRITICAL violations (all resulted in row rejection, logged with reason), 550 WARNING (flagged, row kept for analyst review), 1 INFO. Full breakdown in `validation_failures.csv` — filterable by `table` and `rule_id`.

| Table | In | Out | Rejected | Main reason |
|---|---|---|---|---|
| companies | 92 | 92 | 0 | — |
| profitandloss | 1,276 | 1,073 | 203 | orphan tickers (DQ-03), TTM rows (DQ-07), dup years (DQ-02) |
| balancesheet | 1,312 | 1,140 | 172 | same pattern |
| cashflow | 1,187 | 1,057 | 130 | same pattern |
| documents | 1,585 | 1,456 | 129 | orphan tickers (DQ-03) |
| financial_ratios_reference | 1,184 | 1,041 | 143 | orphan tickers (DQ-03) |
| analysis | 20 | 16 | 4 | orphan ticker WIPRO |
| prosandcons | 16 | 14 | 2 | orphan tickers |
| sectors, stock_prices, market_cap, peer_groups | — | — | 0 | already clean |

## Manual QA (Day 6) — 5 random companies

`HINDALCO`, `BOSCHLTD`, `IRCTC`, `TATAMOTORS`, `AMBUJACEM` — all loaded with 10–13 years of P&L/BS/CF history, year ranges and latest-year sales/profit figures are realistic at large-cap Indian scale (e.g. TATAMOTORS FY24 sales ₹4,37,928 Cr, matches real-world order of magnitude). `JIOFIN` correctly flagged by DQ-16 for only 2 years of history — legitimate, since Jio Financial Services only listed in 2023, not a data defect.

## Decisions you should be ready to explain in review

1. **Loaded 12 tables, not the "10" your ticket lists.** The ticket's list includes `financial_ratios` and `peer_groups` but drops `market_cap`, while also stating "12 source files." Kept `market_cap` in because Module 6 (Valuation) and the Screener's P/E filters need it — dropping it now would just break Sprint 4/6 silently.
2. **`financial_ratios.xlsx` loaded as `financial_ratios_reference`, not `financial_ratios`.** That file already contains the same 13 KPI columns Module 2 is specced to compute. Keeping it separate means Module 2 can build its own engine and cross-check against this file (per AC-05/AC-06) instead of the name colliding.
3. **`documents.xlsx` — the zip actually ships it as `downloads.xlsx`.** Same schema, just renamed on load. Worth a heads-up to whoever owns the source files.
4. **DQ-13 (Annual Report URL validity) could not run live** in this sandbox — network here doesn't reach bseindia.com. The check is fully implemented (`validator.check_dq13_url_validity`) and will do real `requests.head()` calls the moment it's run from a machine with normal internet access; right now it logs "URL check skipped — network unavailable" rather than faking a pass. Worth running for real before Sprint 6 sign-off.
5. Renamed each table's meaningless integer `id` column to `source_row_id` to avoid confusion with `companies.id` (the real ticker PK used in every FK).

## Not yet done (by design — later sprints)

`make ratios` / `make report` / `make dashboard` / `make api` are stubbed with a message pointing to the sprint that owns them. `sector_roce_notes.csv`-style cross-checks and anything needing `financial_ratios` (computed) start in Sprint 2.
