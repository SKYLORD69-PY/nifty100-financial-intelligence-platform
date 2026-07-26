# Sprint 2 — Financial Ratio Engine — Summary

Sprint dates: Day 08–14 · Due 17 Jul 2026 · Epic 02 (Financial Ratio Engine)

## Exit criteria — all pass

| # | Criterion | Result |
|---|---|---|
| 1 | `SELECT COUNT(*) FROM financial_ratios` >= 1,100 | ✅ 1,155 |
| 2 | All 14+ KPI columns populated, zero null-only columns | ✅ 52 columns, every column has data for at least some rows (nulls are legitimate per-row — e.g. ROE is null where equity+reserves <= 0, not systematically empty) |
| 3 | All KPI formula unit tests pass, 0 failures | ✅ 103/103 (57 new this sprint: 12 profitability, 14 leverage/efficiency, 14 CAGR, 15 cash flow/capital allocation, plus 2 count-guards — ticket asked for 20, went further given the scope) |
| 4 | Manual spot-check: ROE + 5yr Revenue CAGR for 3 companies within 0.1% | ✅ see below |
| 5 | `ratio_edge_cases.log` exists, every entry documented with a category | ✅ 56 entries across 4 categories (one of which — see Finding #3 — isn't one of the ticket's original 3) |
| 6 | Sprint 2 review completed and signed off | ⬜ pending your review |

## What got built

- `src/analytics/ratios.py` — profitability, leverage, efficiency (Days 8–9)
- `src/analytics/cagr.py` — CAGR engine, all 6 edge cases (Day 10)
- `src/analytics/cashflow_kpis.py` — FCF, CFO quality, CapEx intensity, FCF conversion, 8-pattern capital allocation classifier (Day 11)
- `src/analytics/engine.py` — orchestration: loads P&L/BS/CF, computes all 52 columns, writes `financial_ratios` + `capital_allocation.csv`
- `src/analytics/edge_case_review.py` — Day 13 bank carve-out confirmation + ROCE/ROE cross-check
- `tests/kpi/test_ratios.py`, `test_cagr.py`, `test_cashflow_kpis.py` — 103 tests total (46 Sprint 1 + 57 Sprint 2)
- `financial_ratios` table (SQLite, 1,155 rows × 52 columns), `output/capital_allocation.csv`, `output/ratio_edge_cases.log`
- `make ratios` now runs the engine + edge case review; wired into the Makefile

## Manual spot-check (Day 12)

| Company | Computed ROE (2024-03) | Computed Revenue CAGR 5yr |
|---|---|---|
| TCS | 50.94% | 10.46% |
| RELIANCE | 9.96% | 9.61% |
| ITC | 27.85% | 7.95% |

Recomputed independently by hand from the raw P&L/BS figures for all three — matched to within floating-point precision (well under the 0.1% tolerance).

## Demo (Day 14) — 5 companies, all KPIs

TCS, RELIANCE, HDFCBANK, ITC, MARUTI — full row shown in the demo CSV. Numbers are sector-plausible: ITC's near-zero D/E and 363x interest coverage (debt-free FMCG major), HDFCBANK's high D/E (structurally normal for a bank, correctly not flagged by `high_leverage_flag`), TCS's 87x interest coverage — nothing jumps out as obviously wrong.

## Screener preview (Day 14)

ROE > 15% AND D/E < 1 → **38 companies** on the raw table (exit gate: 15–50, passes) — but the top 3 by ROE were BEL (4,744%), HAL (3,817%), and INDIGO (893%), which is exactly the balance-sheet-scale-anomaly companies from Finding #3 below polluting the ranking. Excluding those 4 flagged companies: **34 companies**, still within range, and the top of the list (NESTLEIND, BRITANNIA, TCS, LICI, COALINDIA, INFY, ITC...) is a business-sensible set of high-quality large caps.

## Three things I found that weren't in the ticket

**1. TCS's raw `cashflow.xlsx` had 12 corrupted rows** — dated `2026-03-13` through `2026-03-24` (sequential days, not fiscal year-ends). Every other datetime entry across all three time-series tables has day-of-month == 1. These 12 rows would normally collapse under ordinary dedup into a single row that *looks* like a normal `2026-03` entry but whose figures are garbage. Added a new rule, `DQ-07-EXT`, to Sprint 1's validator (`src/etl/validator.py`) that rejects any raw date with day-of-month != 1, and re-ran `make load`. All 46 Sprint 1 tests still pass. If your team reviews this, it's a legitimate scope decision to flag — I went back and patched the ETL layer rather than filtering it out locally in the ratio engine, since every future module reads from `cashflow` too.

**2. A real bug in the capital allocation classifier**: `None` values silently become `NaN` when they round-trip through a pandas DataFrame (`nan is None` is `False` in Python), so the sign function's `if x is None` check never caught missing CFO/CFI/CFF data — those rows got a fabricated `+`/`-` sign instead of the "missing data" sentinel, which meant ~100 rows with genuinely absent cash flow data were mislabeled with a real-looking pattern like "Pre-Revenue" instead of "Uncategorised". Fixed, and added a regression test (`test_capital_allocation_uncategorised_when_component_is_nan_not_none`) specifically because my original test used a Python `None` literal directly and never exercised the pandas round-trip that caused the real bug.

**3. A data quality issue that doesn't fit the ticket's 3 anomaly categories**: BEL, HAL, INDIGO, and LT show `sales / total_assets` ratios of 20x–145x, consistently across their *entire* reported history — a real company is typically 0.1x–5x. This isn't a single-year glitch or a display-formatting bug, it's the underlying `balance_sheet` figures being wrong at the source for these 4 companies specifically. Every ratio using `total_assets` or `equity+reserves` as a denominator (ROE, ROCE, ROA, D/E, Asset Turnover) is unreliable for them until the source spreadsheet is corrected. I did **not** try to guess a correction factor and rescale — that risks fabricating data. Instead:
   - Added a 4th log category, "balance sheet scale anomaly", distinct from data source issue / version difference / formula discrepancy
   - Added a `bs_scale_anomaly_flag` column directly on `financial_ratios` so Sprint 3's screener and Sprint 4's dashboard can filter these out programmatically instead of needing to know to read a log file

## ROCE/ROE cross-check against companies.xlsx (Day 13)

23 companies in `Financials` broad_sector (your ticket says 19 — actual loaded `sectors.xlsx` shows 23; used actual data, noted in the log). `high_leverage_flag` correctly suppressed for all of them.

36/90 ROCE comparisons and 19/91 ROE comparisons flagged as anomalies. Most are categorized "formula discrepancy" — worth knowing why there are so many: the spec's ROCE formula uses a single year-end balance sheet snapshot, but the standard textbook convention (and quite possibly Screener.in's own methodology, which is companies.xlsx's source) uses the *average* of opening and closing capital employed. That would explain a good chunk of this bucket systematically, not just as isolated one-offs. I implemented what Day 8 specified (year-end snapshot) rather than switching to an average, since that's what the ticket asked for — flagging this now in case your team wants to revisit it.

A few specific patterns worth knowing about, not just averages:
- **TCS, HDFCLIFE, ICICIPRULI**: source ROE ~100x smaller than computed (e.g. TCS: 0.52 vs 50.94) — the source field is stored as a decimal fraction instead of a percentage. Matches the anomaly your ticket already called out for TCS specifically.
- **GODREJCP, TATASTEEL**: computed ROE is negative, source is positive — both companies had real, publicly-reported losses in FY24 (impairments/restructuring), and the source figure looks like it predates that.

## Not yet done (later sprints)

Composite Quality Score's D/E component isn't sector-adjusted (a bank's structurally-high D/E drags its score down the same as it would for a non-financial) — the master spec's formula doesn't call for a sector adjustment here, only in the standalone `high_leverage_flag`. Worth a team discussion before Sprint 3's screener leans on `composite_quality_score` for ranking financials.
