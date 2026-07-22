"""Financial Ratio Engine — Sprint 2, Day 12 orchestration.

Reads profitandloss / balancesheet / cashflow / companies / sectors from
nifty100.db, computes every KPI specified across Days 8-11, and writes:

  - the `financial_ratios` table (SQLite)
  - output/capital_allocation.csv
  - output/ratio_edge_cases.log        (Day 13, see edge_case_review.py)

DESIGN DECISIONS worth knowing about before reading the code:

  1. ANCHOR = UNION of (company_id, year) across P&L/BS/CF (1,156 keys),
     not an inner join (1,044 keys — short of the >=1,100 exit criterion).
     Left-joining all three onto that union means a row missing one
     statement still gets computed for whatever ratios its other two
     statements support; ratios needing the missing statement are None
     for that row, which correctly reflects a real data gap rather than
     silently dropping the company-year entirely.

  2. Composite Quality Score's "FCF_score" component uses FCF Conversion
     Rate (FCF/operating_profit, a %) rather than absolute FCF in Rs
     Crore. The master spec never says how an absolute, company-size-
     dependent Crore figure becomes a comparable 0-100 score — winsorising
     raw FCF cross-sectionally would mostly just measure company size.
     A scale-invariant ratio is the only version of "FCF quality" that
     survives cross-sectional comparison.

  3. Capital allocation's "high CFO/PAT" split (Reinvestor vs Shareholder
     Returns) reuses the row's own CFO Quality Score (the trailing-5yr
     averaged CFO/PAT, >1.0 cutoff) rather than inventing a second,
     undefined single-year ratio — the ticket only ever defines "CFO/PAT"
     once, as the Quality Score.

  4. Per-year cross-sectional winsorisation (composite score, sector-
     relative ROCE benchmark) is skipped for any (year, metric) with
     fewer than 5 non-null observations — percentile bands aren't
     meaningful with fewer than that.
"""

from __future__ import annotations

import logging
import sqlite3
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from analytics import cagr, cashflow_kpis as cfk, ratios  # noqa: E402

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

MIN_COHORT_SIZE = 5  # minimum non-null observations for cross-sectional scoring

FINANCIAL_RATIOS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS financial_ratios (
    company_id                         TEXT NOT NULL,
    year                               TEXT NOT NULL,
    net_profit_margin_pct              NUMERIC,
    operating_profit_margin_pct        NUMERIC,
    opm_source_diff_pct                NUMERIC,
    opm_mismatch_flag                  INTEGER,
    return_on_equity_pct               NUMERIC,
    return_on_capital_employed_pct     NUMERIC,
    roce_benchmark_flag                TEXT,
    return_on_assets_pct               NUMERIC,
    debt_to_equity                     NUMERIC,
    high_leverage_flag                 INTEGER,
    interest_coverage                  NUMERIC,
    icr_label                          TEXT,
    icr_warning_flag                   INTEGER,
    net_debt_cr                        NUMERIC,
    asset_turnover                     NUMERIC,
    free_cash_flow_cr                  NUMERIC,
    capex_cr                           NUMERIC,
    capex_intensity_pct                NUMERIC,
    capex_intensity_label              TEXT,
    fcf_conversion_rate_pct            NUMERIC,
    earnings_per_share                 NUMERIC,
    book_value_per_share               NUMERIC,
    dividend_payout_ratio_pct          NUMERIC,
    total_debt_cr                      NUMERIC,
    cash_from_operations_cr            NUMERIC,
    revenue_cagr_3yr                   NUMERIC,
    revenue_cagr_3yr_flag              TEXT,
    revenue_cagr_5yr                   NUMERIC,
    revenue_cagr_5yr_flag              TEXT,
    revenue_cagr_10yr                  NUMERIC,
    revenue_cagr_10yr_flag             TEXT,
    pat_cagr_3yr                       NUMERIC,
    pat_cagr_3yr_flag                  TEXT,
    pat_cagr_5yr                       NUMERIC,
    pat_cagr_5yr_flag                  TEXT,
    pat_cagr_10yr                      NUMERIC,
    pat_cagr_10yr_flag                 TEXT,
    eps_cagr_3yr                       NUMERIC,
    eps_cagr_3yr_flag                  TEXT,
    eps_cagr_5yr                       NUMERIC,
    eps_cagr_5yr_flag                  TEXT,
    eps_cagr_10yr                      NUMERIC,
    eps_cagr_10yr_flag                 TEXT,
    cfo_quality_score                  NUMERIC,
    cfo_quality_label                  TEXT,
    cfo_sign                           TEXT,
    cfi_sign                           TEXT,
    cff_sign                           TEXT,
    pattern_label                      TEXT,
    composite_quality_score            NUMERIC,
    bs_scale_anomaly_flag              INTEGER,
    PRIMARY KEY (company_id, year),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE INDEX IF NOT EXISTS idx_financial_ratios_company
    ON financial_ratios(company_id);
"""


def _v(row, col):
    """Sanitise a merged-row field: NaN/missing -> None, else the value."""
    val = row.get(col)
    if val is None:
        return None
    if isinstance(val, float) and pd.isna(val):
        return None
    return val


def ensure_financial_ratios_table(conn: sqlite3.Connection) -> None:
    """Create the computed ratios table when running against a fresh ETL DB."""
    conn.executescript(FINANCIAL_RATIOS_SCHEMA_SQL)


# ---------------------------------------------------------------------------
# Load + merge
# ---------------------------------------------------------------------------
def load_base_tables(db_path: str) -> dict[str, pd.DataFrame]:
    conn = sqlite3.connect(db_path)
    tables = {
        "pl": pd.read_sql("SELECT * FROM profitandloss", conn),
        "bs": pd.read_sql("SELECT * FROM balancesheet", conn),
        "cf": pd.read_sql("SELECT * FROM cashflow", conn),
        "companies": pd.read_sql("SELECT * FROM companies", conn),
        "sectors": pd.read_sql("SELECT * FROM sectors", conn),
    }
    conn.close()
    return tables


def build_merged_frame(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    pl, bs, cf = tables["pl"], tables["bs"], tables["cf"]
    anchor = (
        pd.concat(
            [
                pl[["company_id", "year"]],
                bs[["company_id", "year"]],
                cf[["company_id", "year"]],
            ]
        )
        .drop_duplicates()
        .reset_index(drop=True)
    )
    pl2 = pl.drop(columns=["source_row_id"])
    bs2 = bs.drop(columns=["source_row_id"])
    cf2 = cf.drop(columns=["source_row_id"])

    df = anchor.merge(pl2, on=["company_id", "year"], how="left")
    df = df.merge(bs2, on=["company_id", "year"], how="left")
    df = df.merge(cf2, on=["company_id", "year"], how="left")

    sec = tables["sectors"][["company_id", "broad_sector", "sub_sector"]]
    df = df.merge(sec, on="company_id", how="left")

    comp = tables["companies"][["id", "face_value"]].rename(
        columns={"id": "company_id"}
    )
    df = df.merge(comp, on="company_id", how="left")
    return df


# ---------------------------------------------------------------------------
# Row-level ratios (Days 8, 9, part of 11) — need only the current row
# ---------------------------------------------------------------------------
def compute_row_level(
    df: pd.DataFrame, sector_median_roce: dict[tuple[str, str], float]
) -> pd.DataFrame:
    records = []
    for _, row in df.iterrows():
        sales, net_profit = _v(row, "sales"), _v(row, "net_profit")
        op_profit, opm_pct = _v(row, "operating_profit"), _v(row, "opm_percentage")
        other_income, interest, depreciation = (
            _v(row, "other_income"),
            _v(row, "interest"),
            _v(row, "depreciation"),
        )
        equity_capital, reserves, borrowings = (
            _v(row, "equity_capital"),
            _v(row, "reserves"),
            _v(row, "borrowings"),
        )
        total_assets, investments = _v(row, "total_assets"), _v(row, "investments")
        cfo, cfi, cff = (
            _v(row, "operating_activity"),
            _v(row, "investing_activity"),
            _v(row, "financing_activity"),
        )
        broad_sector = row.get("broad_sector")

        npm = (
            ratios.net_profit_margin(net_profit, sales)
            if net_profit is not None
            else None
        )
        opm = (
            ratios.operating_profit_margin(op_profit, sales)
            if op_profit is not None
            else None
        )
        opm_chk = ratios.opm_cross_check(opm, opm_pct)
        roe = (
            ratios.return_on_equity(net_profit, equity_capital, reserves)
            if net_profit is not None
            else None
        )
        roce = (
            ratios.return_on_capital_employed(
                op_profit, depreciation, equity_capital, reserves, borrowings
            )
            if op_profit is not None
            else None
        )
        roce_flag = ratios.roce_benchmark_flag(
            roce, broad_sector, sector_median_roce.get((broad_sector, row["year"]))
        )
        roa = (
            ratios.return_on_assets(net_profit, total_assets)
            if net_profit is not None
            else None
        )
        de = (
            ratios.debt_to_equity(borrowings, equity_capital, reserves)
            if borrowings is not None
            else None
        )
        hlf = ratios.high_leverage_flag(de, broad_sector)
        icr = (
            ratios.interest_coverage(op_profit, other_income, interest)
            if op_profit is not None
            else None
        )
        icr_lbl = ratios.icr_label(icr, interest)
        icr_warn = ratios.icr_warning_flag(icr)
        nd = (
            ratios.net_debt(borrowings, investments) if borrowings is not None else None
        )
        at = ratios.asset_turnover(sales, total_assets) if sales is not None else None

        fcf = (
            cfk.free_cash_flow(cfo, cfi) if cfo is not None or cfi is not None else None
        )
        capex = (
            cfk.capex_intensity(cfi, sales)
            if cfi is not None and sales is not None
            else cfk.CapexIntensity(None, None)
        )
        fcf_conv = (
            cfk.fcf_conversion_rate(fcf, op_profit)
            if fcf is not None and op_profit is not None
            else None
        )

        records.append(
            {
                "company_id": row["company_id"],
                "year": row["year"],
                "net_profit_margin_pct": npm,
                "operating_profit_margin_pct": opm,
                "opm_source_diff_pct": opm_chk.diff,
                "opm_mismatch_flag": opm_chk.mismatch,
                "return_on_equity_pct": roe,
                "return_on_capital_employed_pct": roce,
                "roce_benchmark_flag": roce_flag,
                "return_on_assets_pct": roa,
                "debt_to_equity": de,
                "high_leverage_flag": hlf,
                "interest_coverage": icr,
                "icr_label": icr_lbl,
                "icr_warning_flag": icr_warn,
                "net_debt_cr": nd,
                "asset_turnover": at,
                "free_cash_flow_cr": fcf,
                "capex_cr": abs(cfi) if cfi is not None else None,
                "capex_intensity_pct": capex.pct,
                "capex_intensity_label": capex.label,
                "fcf_conversion_rate_pct": fcf_conv,
                "earnings_per_share": _v(row, "eps"),
                "book_value_per_share": (
                    (equity_capital + reserves) / (equity_capital / row["face_value"])
                    if equity_capital is not None
                    and reserves is not None
                    and row.get("face_value") not in (None, 0)
                    and equity_capital != 0
                    else None
                ),
                "dividend_payout_ratio_pct": _v(row, "dividend_payout"),
                "total_debt_cr": borrowings,
                "cash_from_operations_cr": cfo,
                "_cfo_raw": cfo,
                "_cfi_raw": cfi,
                "_cff_raw": cff,  # kept for capital-allocation pass below
            }
        )
    return pd.DataFrame(records)


def compute_sector_median_roce(df: pd.DataFrame) -> dict[tuple[str, str], float]:
    """Per-(broad_sector, year) median ROCE, restricted to Financials since
    that's the only sector needing the sector-relative benchmark (Day 8)."""
    fin = df[df["broad_sector"] == "Financials"].copy()
    fin["_roce"] = fin.apply(
        lambda r: (
            ratios.return_on_capital_employed(
                _v(r, "operating_profit"),
                _v(r, "depreciation"),
                _v(r, "equity_capital"),
                _v(r, "reserves"),
                _v(r, "borrowings"),
            )
            if _v(r, "operating_profit") is not None
            else None
        ),
        axis=1,
    )
    medians = fin.groupby("year")["_roce"].median(numeric_only=True)
    return {("Financials", year): val for year, val in medians.items() if pd.notna(val)}


# ---------------------------------------------------------------------------
# Time-series-dependent metrics (Day 10 CAGR, Day 11 CFO quality)
# ---------------------------------------------------------------------------
def compute_timeseries_columns(
    merged: pd.DataFrame, row_level: pd.DataFrame
) -> pd.DataFrame:
    sales_series: dict[str, dict[str, float]] = {}
    pat_series: dict[str, dict[str, float]] = {}
    eps_series: dict[str, dict[str, float]] = {}
    cfo_pat_by_company_year: dict[str, dict[str, tuple]] = {}

    for _, row in merged.iterrows():
        cid, yr = row["company_id"], row["year"]
        sales_series.setdefault(cid, {})[yr] = _v(row, "sales")
        pat_series.setdefault(cid, {})[yr] = _v(row, "net_profit")
        eps_series.setdefault(cid, {})[yr] = _v(row, "eps")
        cfo_pat_by_company_year.setdefault(cid, {})[yr] = (
            _v(row, "operating_activity"),
            _v(row, "net_profit"),
        )

    windows = [3, 5, 10]
    out_records = []
    for _, row in row_level.iterrows():
        cid, yr = row["company_id"], row["year"]
        rec = {"company_id": cid, "year": yr}
        for metric_name, series in [
            ("revenue", sales_series),
            ("pat", pat_series),
            ("eps", eps_series),
        ]:
            comp_series = {
                y: v for y, v in series.get(cid, {}).items() if v is not None
            }
            for w in windows:
                result = cagr.cagr_for_window(comp_series, yr, w)
                rec[f"{metric_name}_cagr_{w}yr"] = result.value
                rec[f"{metric_name}_cagr_{w}yr_flag"] = result.flag

        # trailing-5yr CFO/PAT pairs ending at this row's year
        yyyy, mm = yr.split("-")
        pairs = []
        for back in range(5):
            lookup_year = f"{int(yyyy) - back:04d}-{mm}"
            pair = cfo_pat_by_company_year.get(cid, {}).get(lookup_year)
            if pair and pair[0] is not None and pair[1] is not None:
                pairs.append(pair)
        cfo_q = cfk.cfo_quality_score(pairs)
        rec["cfo_quality_score"] = cfo_q.score
        rec["cfo_quality_label"] = cfo_q.label
        out_records.append(rec)
    return pd.DataFrame(out_records)


# ---------------------------------------------------------------------------
# Capital allocation classification (Day 11)
# ---------------------------------------------------------------------------
def compute_capital_allocation(
    row_level: pd.DataFrame, ts_cols: pd.DataFrame
) -> pd.DataFrame:
    joined = row_level.merge(
        ts_cols[["company_id", "year", "cfo_quality_score"]],
        on=["company_id", "year"],
        how="left",
    )
    records = []
    for _, row in joined.iterrows():
        alloc = cfk.classify_capital_allocation(
            cfo=row["_cfo_raw"],
            cfi=row["_cfi_raw"],
            cff=row["_cff_raw"],
            cfo_pat_ratio=row["cfo_quality_score"],
        )
        records.append(
            {
                "company_id": row["company_id"],
                "year": row["year"],
                "cfo_sign": alloc.cfo_sign,
                "cfi_sign": alloc.cfi_sign,
                "cff_sign": alloc.cff_sign,
                "pattern_label": alloc.pattern_label,
            }
        )
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Composite Quality Score — cross-sectional per year (Day 12 required column)
# ---------------------------------------------------------------------------
def _winsorised_score(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    valid = series.dropna()
    if len(valid) < MIN_COHORT_SIZE:
        return pd.Series([np.nan] * len(series), index=series.index)
    p10, p90 = valid.quantile(0.10), valid.quantile(0.90)
    if p90 == p10:
        return pd.Series(
            [50.0 if pd.notna(v) else np.nan for v in series], index=series.index
        )
    clipped = series.clip(lower=p10, upper=p90)
    scaled = (clipped - p10) / (p90 - p10) * 100
    return scaled if higher_is_better else (100 - scaled)


def compute_composite_quality_score(row_level: pd.DataFrame) -> pd.Series:
    df = row_level.copy()
    scores = pd.Series(np.nan, index=df.index)
    for year, grp in df.groupby("year"):
        idx = grp.index
        roe_score = _winsorised_score(grp["return_on_equity_pct"])
        fcf_score = _winsorised_score(
            grp["fcf_conversion_rate_pct"]
        )  # see module docstring, decision #2
        roce_score = _winsorised_score(grp["return_on_capital_employed_pct"])
        de_score = _winsorised_score(grp["debt_to_equity"], higher_is_better=False)
        composite = (
            0.30 * roe_score + 0.25 * fcf_score + 0.25 * roce_score + 0.20 * de_score
        )
        scores.loc[idx] = composite
    return scores


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run_ratio_engine(
    db_path: str = "data/nifty100.db", output_dir: str = "output"
) -> pd.DataFrame:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Loading base tables from %s", db_path)
    tables = load_base_tables(db_path)
    merged = build_merged_frame(tables)
    logger.info(
        "Merged anchor: %d company-year rows (union of P&L/BS/CF keys)", len(merged)
    )

    sector_median_roce = compute_sector_median_roce(merged)
    logger.info("Computing row-level ratios (Days 8-9, 11)...")
    row_level = compute_row_level(merged, sector_median_roce)

    logger.info("Computing CAGR + CFO quality time-series columns (Days 10-11)...")
    ts_cols = compute_timeseries_columns(merged, row_level)

    logger.info("Classifying capital allocation patterns (Day 11)...")
    capital_alloc = compute_capital_allocation(row_level, ts_cols)

    # assemble final table
    final = row_level.drop(columns=["_cfo_raw", "_cfi_raw", "_cff_raw"])
    final = final.merge(ts_cols, on=["company_id", "year"], how="left")
    final = final.merge(capital_alloc, on=["company_id", "year"], how="left")
    final["composite_quality_score"] = compute_composite_quality_score(row_level).values

    from analytics.edge_case_review import BS_SCALE_ANOMALY_IDS, run_edge_case_review

    final["bs_scale_anomaly_flag"] = (
        final["company_id"].isin(BS_SCALE_ANOMALY_IDS).astype(int)
    )

    # bool -> int for SQLite storage
    for col in ["opm_mismatch_flag", "high_leverage_flag", "icr_warning_flag"]:
        final[col] = final[col].astype(bool).astype(int)

    logger.info(
        "Writing financial_ratios table (%d rows, %d columns)...",
        len(final),
        len(final.columns),
    )
    conn = sqlite3.connect(db_path)
    ensure_financial_ratios_table(conn)
    conn.execute("DELETE FROM financial_ratios")
    final.to_sql("financial_ratios", conn, if_exists="append", index=False)
    conn.commit()
    row_count = conn.execute("SELECT COUNT(*) FROM financial_ratios").fetchone()[0]
    conn.close()
    logger.info(
        "financial_ratios table now has %d rows (exit criterion: >= 1,100)", row_count
    )

    capital_alloc.to_csv(output_dir / "capital_allocation.csv", index=False)
    logger.info(
        "Wrote %s (%d rows)", output_dir / "capital_allocation.csv", len(capital_alloc)
    )
    logger.info(
        "Capital allocation pattern distribution:\n%s",
        capital_alloc["pattern_label"].value_counts().to_string(),
    )
    run_edge_case_review(db_path=db_path, output_dir=str(output_dir))
    logger.info("Wrote %s", output_dir / "ratio_edge_cases.log")

    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db-path", default="data/nifty100.db")
    parser.add_argument("--output-dir", default="output")
    args = parser.parse_args()
    run_ratio_engine(db_path=args.db_path, output_dir=args.output_dir)
