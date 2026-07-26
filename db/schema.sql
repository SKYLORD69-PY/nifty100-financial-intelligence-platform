-- Nifty 100 Financial Intelligence Platform
-- SQLite schema — Sprint 1 (Module 1: Data Ingestion & ETL)
--
-- DESIGN DECISIONS (deviations from the literal "10 tables" wording in the
-- project doc / sprint ticket — both of which list slightly different,
-- internally-inconsistent sets of 10 out of the 12 stated source files):
--
--   1. All 12 source files (7 core + 5 supplementary) are loaded as 12
--      tables. `market_cap` is included even though the sprint ticket's
--      "10 tables" list omits it, because Module 6 (Valuation), the
--      Screener's P/E filters, and the Dashboard all hard-depend on it.
--
--   2. The pre-existing `financial_ratios.xlsx` supplementary file is
--      loaded into a table named `financial_ratios_reference`, NOT
--      `financial_ratios`. Module 2 (Financial Ratio Engine, Sprint 2)
--      is specified to COMPUTE a 50+ KPI `financial_ratios` table from
--      raw P&L/BS/CF — using this pre-existing file as its name would
--      collide with that output. This file is kept as-is so Module 2 can
--      cross-validate its computed values against it (see AC-05/AC-06).
--
--   3. Source integer `id` columns (row counters, "not analytically
--      meaningful" per the doc) are renamed to `source_row_id` in every
--      child table to avoid confusion with `companies.id`, which is the
--      canonical text ticker primary key referenced by every FK below.
--
--   4. `documents.Year` / `documents.Annual_Report` are lower-cased to
--      `year` / `annual_report` for naming consistency with the rest of
--      the schema (snake_case per Section 22 coding standards).

PRAGMA foreign_keys = ON;

-- ── Core datasets ───────────────────────────────────────────────────────

CREATE TABLE companies (
    id                  TEXT PRIMARY KEY,       -- NSE ticker
    company_logo        TEXT,
    company_name        TEXT NOT NULL,
    chart_link          TEXT,
    about_company       TEXT,
    website             TEXT,
    nse_profile         TEXT,
    bse_profile         TEXT,
    face_value          REAL,
    book_value          REAL,
    roce_percentage     REAL,
    roe_percentage      REAL
);

CREATE TABLE profitandloss (
    source_row_id       INTEGER,
    company_id          TEXT NOT NULL,
    year                TEXT NOT NULL,          -- normalised 'YYYY-MM'
    sales                NUMERIC,
    expenses             NUMERIC,
    operating_profit     NUMERIC,
    opm_percentage       NUMERIC,
    other_income         NUMERIC,
    interest             NUMERIC,
    depreciation         NUMERIC,
    profit_before_tax    NUMERIC,
    tax_percentage       NUMERIC,
    net_profit           NUMERIC,
    eps                  NUMERIC,
    dividend_payout      NUMERIC,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE balancesheet (
    source_row_id       INTEGER,
    company_id          TEXT NOT NULL,
    year                TEXT NOT NULL,
    equity_capital       NUMERIC,
    reserves              NUMERIC,
    borrowings            NUMERIC,
    other_liabilities     NUMERIC,
    total_liabilities     NUMERIC,
    fixed_assets          NUMERIC,
    cwip                  NUMERIC,
    investments           NUMERIC,
    other_asset           NUMERIC,
    total_assets           NUMERIC,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE cashflow (
    source_row_id       INTEGER,
    company_id          TEXT NOT NULL,
    year                TEXT NOT NULL,
    operating_activity   NUMERIC,
    investing_activity   NUMERIC,
    financing_activity   NUMERIC,
    net_cash_flow        NUMERIC,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE analysis (
    source_row_id            INTEGER PRIMARY KEY,
    company_id                TEXT NOT NULL,
    compounded_sales_growth   TEXT,             -- raw text, parsed in Module 9 (NLP)
    compounded_profit_growth  TEXT,
    stock_price_cagr          TEXT,
    roe                       TEXT,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE documents (
    source_row_id       INTEGER,
    company_id          TEXT NOT NULL,
    year                INTEGER NOT NULL,        -- calendar year, not FY period
    annual_report        TEXT,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE prosandcons (
    source_row_id       INTEGER PRIMARY KEY,
    company_id          TEXT NOT NULL,
    pros                 TEXT,
    cons                 TEXT,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

-- ── Supplementary datasets ──────────────────────────────────────────────

CREATE TABLE sectors (
    source_row_id        INTEGER,
    company_id           TEXT PRIMARY KEY,
    broad_sector          TEXT NOT NULL,
    sub_sector             TEXT,
    index_weight_pct       REAL,
    market_cap_category    TEXT,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE stock_prices (
    source_row_id        INTEGER,
    company_id           TEXT NOT NULL,
    date                  TEXT NOT NULL,          -- 'YYYY-MM-DD'
    open_price             NUMERIC,
    high_price              NUMERIC,
    low_price                NUMERIC,
    close_price               NUMERIC,
    volume                     INTEGER,
    adjusted_close             NUMERIC,
    PRIMARY KEY (company_id, date),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE market_cap (
    source_row_id        INTEGER,
    company_id           TEXT NOT NULL,
    year                  INTEGER NOT NULL,       -- calendar year
    market_cap_crore       NUMERIC,
    enterprise_value_crore   NUMERIC,
    pe_ratio                  NUMERIC,
    pb_ratio                    NUMERIC,
    ev_ebitda                     NUMERIC,
    dividend_yield_pct              NUMERIC,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

-- Reference/validation table only — see design decision #2 above.
-- Module 2 writes its own COMPUTED table named `financial_ratios`.
CREATE TABLE financial_ratios_reference (
    source_row_id                    INTEGER,
    company_id                       TEXT NOT NULL,
    year                              TEXT NOT NULL,
    net_profit_margin_pct              NUMERIC,
    operating_profit_margin_pct          NUMERIC,
    return_on_equity_pct                   NUMERIC,
    debt_to_equity                           NUMERIC,
    interest_coverage                          NUMERIC,
    asset_turnover                               NUMERIC,
    free_cash_flow_cr                              NUMERIC,
    capex_cr                                         NUMERIC,
    earnings_per_share                                 NUMERIC,
    book_value_per_share                                 NUMERIC,
    dividend_payout_ratio_pct                              NUMERIC,
    total_debt_cr                                            NUMERIC,
    cash_from_operations_cr                                    NUMERIC,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE peer_groups (
    source_row_id     INTEGER,
    peer_group_name    TEXT NOT NULL,
    company_id          TEXT NOT NULL,
    is_benchmark          INTEGER NOT NULL,       -- 0/1 (SQLite has no native bool)
    PRIMARY KEY (peer_group_name, company_id),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

-- Sprint 2 output — the COMPUTED ratio engine table (distinct from the
-- pre-existing financial_ratios_reference loaded in Sprint 1, which this
-- table is cross-validated against; see src/analytics/edge_case_review.py).
-- 52 columns: profitability/leverage/efficiency ratios (Day 8-9), CAGR at
-- 3/5/10yr for revenue/PAT/EPS with edge-case flags (Day 10), cash flow
-- KPIs + capital allocation pattern (Day 11), composite quality score.
CREATE TABLE financial_ratios (
    company_id                        TEXT NOT NULL,
    year                              TEXT NOT NULL,
    net_profit_margin_pct             NUMERIC,
    operating_profit_margin_pct       NUMERIC,
    opm_source_diff_pct               NUMERIC,
    opm_mismatch_flag                 INTEGER,
    return_on_equity_pct              NUMERIC,
    return_on_capital_employed_pct    NUMERIC,
    roce_benchmark_flag               TEXT,
    return_on_assets_pct              NUMERIC,
    debt_to_equity                    NUMERIC,
    high_leverage_flag                INTEGER,
    interest_coverage                 NUMERIC,
    icr_label                         TEXT,
    icr_warning_flag                  INTEGER,
    net_debt_cr                       NUMERIC,
    asset_turnover                    NUMERIC,
    free_cash_flow_cr                 NUMERIC,
    capex_cr                          NUMERIC,
    capex_intensity_pct               NUMERIC,
    capex_intensity_label             TEXT,
    fcf_conversion_rate_pct           NUMERIC,
    earnings_per_share                NUMERIC,
    book_value_per_share              NUMERIC,
    dividend_payout_ratio_pct         NUMERIC,
    total_debt_cr                     NUMERIC,
    cash_from_operations_cr           NUMERIC,
    revenue_cagr_3yr                  NUMERIC,
    revenue_cagr_3yr_flag             TEXT,
    revenue_cagr_5yr                  NUMERIC,
    revenue_cagr_5yr_flag             TEXT,
    revenue_cagr_10yr                 NUMERIC,
    revenue_cagr_10yr_flag            TEXT,
    pat_cagr_3yr                      NUMERIC,
    pat_cagr_3yr_flag                 TEXT,
    pat_cagr_5yr                      NUMERIC,
    pat_cagr_5yr_flag                 TEXT,
    pat_cagr_10yr                     NUMERIC,
    pat_cagr_10yr_flag                TEXT,
    eps_cagr_3yr                      NUMERIC,
    eps_cagr_3yr_flag                 TEXT,
    eps_cagr_5yr                      NUMERIC,
    eps_cagr_5yr_flag                 TEXT,
    eps_cagr_10yr                     NUMERIC,
    eps_cagr_10yr_flag                TEXT,
    cfo_quality_score                 NUMERIC,
    cfo_quality_label                 TEXT,
    cfo_sign                          TEXT,
    cfi_sign                          TEXT,
    cff_sign                          TEXT,
    pattern_label                     TEXT,
    composite_quality_score           NUMERIC,
    bs_scale_anomaly_flag             INTEGER DEFAULT 0,  -- see edge_case_review.py; 1 = exclude from screener/ranking
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE INDEX idx_finratios_company ON financial_ratios(company_id);

-- ── Indexes for common query patterns (screener, peer, sector joins) ────

CREATE INDEX idx_pl_company ON profitandloss(company_id);
CREATE INDEX idx_bs_company ON balancesheet(company_id);
CREATE INDEX idx_cf_company ON cashflow(company_id);
CREATE INDEX idx_sp_company ON stock_prices(company_id);
CREATE INDEX idx_mc_company ON market_cap(company_id);
CREATE INDEX idx_fr_company ON financial_ratios_reference(company_id);
CREATE INDEX idx_pg_company ON peer_groups(company_id);
CREATE INDEX idx_sectors_broad ON sectors(broad_sector);
