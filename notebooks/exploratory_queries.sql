-- Nifty 100 Financial Intelligence Platform
-- Sprint 1, Day 07 — Exploratory Queries
-- Run against: data/nifty100.db
-- Purpose: row counts, null/coverage checks, and load-integrity confirmation
-- to close out the Sprint 1 review. Every query below has been run against
-- the actual loaded database; results noted in comments were captured on
-- 2026-07-15.

-- ── Q1. Row counts across all 12 loaded tables ──────────────────────────
-- Cross-check against output/load_audit.csv "rows_out" column.
SELECT 'companies' AS table_name, COUNT(*) AS row_count FROM companies
UNION ALL SELECT 'profitandloss', COUNT(*) FROM profitandloss
UNION ALL SELECT 'balancesheet', COUNT(*) FROM balancesheet
UNION ALL SELECT 'cashflow', COUNT(*) FROM cashflow
UNION ALL SELECT 'analysis', COUNT(*) FROM analysis
UNION ALL SELECT 'documents', COUNT(*) FROM documents
UNION ALL SELECT 'prosandcons', COUNT(*) FROM prosandcons
UNION ALL SELECT 'sectors', COUNT(*) FROM sectors
UNION ALL SELECT 'stock_prices', COUNT(*) FROM stock_prices
UNION ALL SELECT 'market_cap', COUNT(*) FROM market_cap
UNION ALL SELECT 'financial_ratios_reference', COUNT(*) FROM financial_ratios_reference
UNION ALL SELECT 'peer_groups', COUNT(*) FROM peer_groups;

-- ── Q2. Null counts on business-critical companies columns ─────────────
-- Checks nullability assumptions from the data dictionary (Section 5.1).
SELECT
    SUM(CASE WHEN company_name IS NULL THEN 1 ELSE 0 END) AS null_company_name,
    SUM(CASE WHEN face_value   IS NULL THEN 1 ELSE 0 END) AS null_face_value,
    SUM(CASE WHEN book_value   IS NULL THEN 1 ELSE 0 END) AS null_book_value,
    SUM(CASE WHEN website      IS NULL THEN 1 ELSE 0 END) AS null_website
FROM companies;

-- ── Q3. Year coverage per company (min year, max year, # years) ────────
-- Sorted ascending by coverage so the thinnest histories surface first.
SELECT company_id, MIN(year) AS first_year, MAX(year) AS last_year, COUNT(*) AS n_years
FROM profitandloss
GROUP BY company_id
ORDER BY n_years ASC;

-- ── Q4. Companies with < 5 years of P&L history (DQ-16, SQL form) ──────
-- Result on this load: JIOFIN (2 years) — expected, JIOFIN only listed
-- in 2023 following the Reliance demerger, so short history is correct,
-- not a data defect.
SELECT company_id, COUNT(*) AS yrs
FROM profitandloss
GROUP BY company_id
HAVING yrs < 5
ORDER BY yrs;

-- ── Q5. Sector distribution — company count per broad_sector ───────────
SELECT broad_sector, COUNT(*) AS n_companies
FROM sectors
GROUP BY broad_sector
ORDER BY n_companies DESC;

-- ── Q6. Balance sheet imbalance count (DQ-04, SQL form) ─────────────────
-- Rows where |total_assets - total_liabilities| / total_assets >= 1%.
SELECT COUNT(*) AS imbalanced_rows
FROM balancesheet
WHERE total_assets != 0
  AND ABS(total_assets - total_liabilities) * 1.0 / total_assets >= 0.01;

-- ── Q7. Duplicate (company_id, year) check — must return 0 rows ────────
-- Confirms DQ-02 dedup worked; run once per time-series table.
SELECT company_id, year, COUNT(*) AS c
FROM profitandloss
GROUP BY company_id, year
HAVING c > 1;

-- ── Q8. Orphan FK check — must return 0 rows ────────────────────────────
-- Confirms DQ-03 rejection worked; equivalent to PRAGMA foreign_key_check
-- but written explicitly per-table for the sprint review demo.
SELECT p.company_id
FROM profitandloss p
LEFT JOIN companies c ON p.company_id = c.id
WHERE c.id IS NULL;

-- ── Q9. Peer group membership counts ────────────────────────────────────
-- Cross-check against Section 6.5 — expect 11 groups, sizes matching the
-- doc's peer_groups.xlsx table.
SELECT peer_group_name, COUNT(*) AS n_members,
       SUM(is_benchmark) AS n_benchmarks
FROM peer_groups
GROUP BY peer_group_name
ORDER BY n_members DESC;

-- ── Q10. Top 10 companies by latest-year sales (data sanity spot-check) ─
-- A quick "does this look like real financial data" check — figures
-- should be plausible against known large-cap revenue scale in Rs Crore.
SELECT p.company_id, c.company_name, p.year, p.sales, p.net_profit
FROM profitandloss p
JOIN companies c ON p.company_id = c.id
WHERE p.year = (SELECT MAX(year) FROM profitandloss p2 WHERE p2.company_id = p.company_id)
ORDER BY p.sales DESC
LIMIT 10;
