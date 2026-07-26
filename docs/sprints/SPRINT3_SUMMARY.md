# Sprint 3 — Screener & Peer Comparison Engine — Summary

Sprint dates: Day 15–21 · Due 24 Jul 2026 · Epics 03 & 04

## Exit criteria — 4 of 5 pass, 1 needs your input

| # | Criterion | Result |
|---|---|---|
| 1 | 6 preset screeners each return 5–50 companies | ⚠️ 5/6 pass. **Value Pick returns 2** — see below, not a bug |
| 2 | `peer_comparison.xlsx` has exactly 11 sheets | ✅ |
| 3 | Peer percentile ranks correct — IT Services & FMCG spot-check | ✅ see below |
| 4 | All DQ rule unit tests pass | ✅ 23/23 (17 rules × 1 test each + a few extra, see note) |
| 5 | Sprint 3 review completed and signed off | ⬜ pending your review |

## What got built

- `config/screener_config.yaml` — all filters + 6 presets + composite score weights, analyst-editable
- `src/analytics/universe.py` — shared "latest valid snapshot per company" builder (screener + peer engine both use this)
- `src/analytics/scoring.py` — winsorised 0–100 scoring, extracted from Sprint 2's engine so both sprints share one implementation
- `src/screener/engine.py` — composite score (universe-wide + sector-relative), generic filter engine, 6 presets
- `src/screener/excel_export.py` — `screener_output.xlsx`, green/red conditional formatting
- `src/analytics/peer.py` — percentile engine, 11 groups × 10 metrics
- `src/analytics/peer_excel_export.py` — `peer_comparison.xlsx`, green/yellow/red percentile bands, gold benchmark row, `=MEDIAN()` summary row
- `src/analytics/radar_charts.py` — 91 PNG radar charts, peer-group-average overlay
- `tests/dq/test_rules.py` — 23 tests, all 17 DQ rules (didn't exist before this sprint — see note below)
- `src/screener/run_sprint3.py` — orchestrates all of the above in the right dependency order; wired into `make screener`

Note on file location: the ticket says `src/screener/engine.py`, the master doc's own directory structure (Section 19) says `src/analytics/screener/engine.py`. Went with the ticket's explicit path since it's more specific.

## Peer percentile spot-checks (Day 21)

**IT Services, ROE**: TCS (50.9%) → percentile 1.00 (highest), TECHM (9.0%) → percentile 0.00 (lowest). Correct.
**FMCG, D/E** (inverted — lower is better): ITC (0.004) → percentile 1.00, BRITANNIA (0.52) → percentile 0.00. Inversion working correctly.

## Composite score: this sprint's formula supersedes Sprint 2's

Sprint 2 built `financial_ratios.composite_quality_score` (30% ROE / 25% FCF conversion / 25% ROCE / 20% D/E). This sprint's ticket specifies a materially different 8-component formula (35% Profitability / 30% Cash Quality / 20% Growth / 15% Leverage) — matches the master doc's own Section 25.1 exactly, and the doc's version history literally anticipates this ("1.2 Post-Sprint 3 — Screener and scoring refinements after testing"). Implemented as a new `composite_score` column (screener-specific) rather than overwriting Sprint 2's column, since other code still references it. Both now exist; `composite_score` is what the screener and radar charts use.

## Three real bugs found and fixed this sprint

**1. Composite score only covered 44/91 companies at first.** The formula requires all 8 weighted components; `fcf_cagr_5yr` alone is null for about half the universe because FCF frequently flips sign year to year, and the CAGR engine correctly returns `None` (TURNAROUND/BOTH_NEGATIVE/etc.) rather than fabricating a number for a sign-flipping series. A strict "all 8 or nothing" score silently dropped half the universe from a "sorted by composite score" ranking. Fixed by reweighting proportionally across whichever components are actually available per row (standard technique for composite indices with partial data — preserves the ticket's relative weights among what's available, doesn't change them). Requires at least 60% of total weight present, not "any 2 of 8." Coverage: 87/91.

**2. Debt-Free Blue Chip was returning 16 leveraged banks.** The Financials D/E carveout (correctly suppresses the D/E filter for banks in *other* presets, since high leverage is structurally normal for a bank) was also firing on this preset — whose entire point is finding companies with *actually* negligible debt. Result: ICICIBANK (D/E 6.4), CANBK (D/E 14.9), and 14 other banks showed up as "debt-free." Fixed: the carveout no longer applies to a negligible-debt check regardless of exact threshold. Also switched the threshold from exact `D/E == 0` to `D/E ≤ 0.05` — the master doc's own glossary defines "Debt-Free" as "zero **or negligible** borrowings," and literal zero only matched 2 companies (most near-debt-free companies carry small lease liabilities under current accounting standards). Now correctly returns 15 companies: ITC, HINDUNILVR, MARUTI, BOSCHLTD, PIDILITIND, and others — a business-sensible list.

**3. `BEL`/`HAL`/`INDIGO`/`LT` (Sprint 2's balance-sheet-scale-anomaly finding) weren't excluded from screener results**, only from `composite_score`. Fixed — they're now excluded from every preset's candidate pool, not just scored as null. Confirmed zero leakage across all 6 presets.

## Value Pick: 2 companies, not a bug

P/E < 20 AND P/B < 3.0 AND D/E < 2.0 AND Dividend Yield > 1% → only **M&M** and **MOTHERSON** qualify. Checked each filter individually: P/E<20 alone matches 15 companies, P/B<3 alone matches 9, but their *intersection* is just 2 — Nifty 100 (India's large-cap index) is currently trading at rich valuations across most constituents, so a genuine low-P/E-and-low-P/B combination is scarce right now. This is a real reflection of current market levels, not a filter bug. I implemented the ticket's exact thresholds rather than loosening them unilaterally — whether to adjust P/E/P/B ceilings to get a bigger candidate list is an investment-methodology call for your team, not something I should decide on my own.

## Two data findings, not fixed (flagging, not guessing)

- **SBIN has zero rows in the raw `balance_sheet` source data** (confirmed at the raw Excel level, not an ETL bug) — yet SBIN is the designated benchmark for the "Public Sector Banks" peer group. It still appears in `peer_percentiles` with a null value/percentile (not silently dropped) so this is visible rather than a mystery gap. The other 3 members (BANKBARODA, CANBK, PNB) rank correctly among themselves.
- **36 companies have no peer group assigned** (peer_groups.xlsx only covers 56 of 92, per Sprint 1's coverage note) — their radar charts fall back to the Nifty 100 average as the reference line instead of a peer average.

## Not yet done (later sprints)

`src/screener/engine.py`'s `apply_filters` supports all 15 ticket-named filters plus 2 added ones (dividend_payout_max, revenue_cagr_3yr_min — both needed by named presets that had no other column to use). Custom analyst-defined filter combinations beyond the 6 presets aren't exposed anywhere yet (no CLI/dashboard hook) — that's Sprint 4's dashboard territory.
