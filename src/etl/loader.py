"""ETL orchestration: Excel -> normalise -> validate -> SQLite.

Usage:
    python src/etl/loader.py
        [--data-dir data] [--db-path data/nifty100.db]
        [--output-dir output] [--skip-url-check]

Produces:
    data/nifty100.db          - 12-table SQLite database (see db/schema.sql)
    output/load_audit.csv     - per-table row counts, rejections, runtime
    output/validation_failures.csv - every DQ rule violation, with severity
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from etl import normaliser, validator  # noqa: E402

# Resolved from __file__, not cwd — works whether this is run as
# `python src/etl/loader.py` from the project root, `make load`, or
# via an IDE's "Run Python File" button (which some setups execute
# with cwd set to the file's own directory, not the project root).
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _apply_ticker_normalisation(
    df: pd.DataFrame, col: str = "company_id"
) -> pd.DataFrame:
    df = df.copy()
    df[f"_raw_{col}"] = df[col]
    df[col] = df[col].apply(normaliser.normalize_ticker)
    return df


def _apply_year_normalisation(df: pd.DataFrame, col: str = "year") -> pd.DataFrame:
    df = df.copy()
    df["_raw_year"] = df[col]
    df[col] = df[col].apply(normaliser.normalize_year)
    return df


class LoadResult:
    """Accumulates audit + violation records across the whole run."""

    def __init__(self):
        self.audit_rows: list[dict] = []
        self.violations: list[dict] = []

    def record_audit(self, table, rows_in, rows_out, rejected, runtime_s):
        self.audit_rows.append(
            {
                "table": table,
                "rows_in": rows_in,
                "rows_out": rows_out,
                "rejected": rejected,
                "timestamp": pd.Timestamp.now().isoformat(timespec="seconds"),
                "runtime_s": round(runtime_s, 3),
            }
        )

    def extend_violations(self, violations: list[dict], table: str | None = None):
        if table:
            for v in violations:
                v.setdefault("table", table)
        self.violations.extend(violations)


def load_companies(data_dir: Path, result: LoadResult) -> set:
    t0 = time.time()
    path = data_dir / "raw" / "companies.xlsx"
    df = pd.read_excel(path, header=1)
    rows_in = len(df)

    df = df.rename(columns={"id": "id"})  # ticker PK, kept as-is
    df["id"] = df["id"].apply(normaliser.normalize_ticker)
    bad = df["id"].isna().sum()
    df = df.dropna(subset=["id"]).reset_index(drop=True)

    result.extend_violations(
        validator.check_dq01_company_pk_uniqueness(df), table="companies"
    )

    result.record_audit("companies", rows_in, len(df), bad, time.time() - t0)
    logger.info("companies: %d in / %d out / %d rejected", rows_in, len(df), bad)
    return df, set(df["id"])


def load_timeseries(
    name: str,
    data_dir: Path,
    valid_ids: set,
    bank_ids: set,
    result: LoadResult,
) -> pd.DataFrame:
    """Shared pipeline for profitandloss / balancesheet / cashflow."""
    t0 = time.time()
    path = data_dir / "raw" / f"{name}.xlsx"
    df = pd.read_excel(path, header=1)
    rows_in = len(df)
    df = df.rename(columns={"id": "source_row_id"})

    df = _apply_ticker_normalisation(df)
    df = _apply_year_normalisation(df)

    df, v_dq08 = validator.check_dq08_ticker_format(df, name)
    df, v_dq07ext = validator.check_dq07ext_suspicious_day_of_month(df, name)
    df, v_dq07 = validator.check_dq07_year_format(df, name)
    df, v_dq03 = validator.check_dq03_fk_integrity(df, name, valid_ids)
    df, v_dq02 = validator.check_dq02_annual_pk_uniqueness(df, name)

    result.extend_violations(v_dq08 + v_dq07ext + v_dq07 + v_dq03 + v_dq02, table=name)

    if name == "balancesheet":
        result.extend_violations(
            validator.check_dq04_balance_sheet_balance(df), table=name
        )
        result.extend_violations(validator.check_dq15_bse_balance_info(df), table=name)
        df, v_dq10 = validator.check_dq10_non_negative_fixed_assets(df)
        result.extend_violations(v_dq10, table=name)
    elif name == "profitandloss":
        result.extend_violations(validator.check_dq05_opm_cross_check(df), table=name)
        result.extend_violations(
            validator.check_dq06_positive_sales(df, bank_ids), table=name
        )
        result.extend_violations(validator.check_dq11_tax_rate_range(df), table=name)
        result.extend_violations(
            validator.check_dq12_dividend_payout_cap(df), table=name
        )
        result.extend_violations(
            validator.check_dq14_eps_sign_consistency(df), table=name
        )
    elif name == "cashflow":
        df, v_dq09 = validator.check_dq09_net_cash_check(df)
        result.extend_violations(v_dq09, table=name)

    df = df.drop(columns=["_raw_company_id", "_raw_year"])
    rejected = rows_in - len(df)
    result.record_audit(name, rows_in, len(df), rejected, time.time() - t0)
    logger.info("%s: %d in / %d out / %d rejected", name, rows_in, len(df), rejected)
    return df


def load_simple_child(
    name: str,
    path: Path,
    header: int,
    valid_ids: set,
    result: LoadResult,
    year_col: str | None = None,
    dedup_cols: list[str] | None = None,
    rename: dict | None = None,
) -> pd.DataFrame:
    """Generic pipeline for tables that key on company_id but don't need
    the full time-series treatment (analysis, prosandcons, sectors,
    peer_groups) or that dedup on a non-'year' column (documents,
    stock_prices, market_cap use 'year'/'date' consistently so they also
    go through here with dedup_cols supplied).
    """
    t0 = time.time()
    df = pd.read_excel(path, header=header)
    rows_in = len(df)
    if rename:
        df = df.rename(columns=rename)
    if "id" in df.columns:
        df = df.rename(columns={"id": "source_row_id"})

    df = _apply_ticker_normalisation(df)
    df, v_dq08 = validator.check_dq08_ticker_format(df, name)
    df, v_dq03 = validator.check_dq03_fk_integrity(df, name, valid_ids)
    result.extend_violations(v_dq08 + v_dq03, table=name)

    if year_col:
        df = _apply_year_normalisation(df, year_col)
        df, v_dq07 = validator.check_dq07_year_format(
            df, name, year_col=year_col, raw_year_col="_raw_year"
        )
        # for calendar-year columns (documents/market_cap) collapse back to bare int
        result.extend_violations(v_dq07, table=name)

    if dedup_cols:
        dupe_mask = df.duplicated(subset=dedup_cols, keep=False)
        for _, row in df[dupe_mask].iterrows():
            result.violations.append(
                {
                    "rule_id": "DQ-02-EXT",
                    "company_id": row.get("company_id"),
                    "year": row.get(year_col) if year_col else None,
                    "field": str(dedup_cols),
                    "issue": f"Duplicate {dedup_cols} in {name} (extended DQ-02 dedup); keeping last occurrence",
                    "severity": "WARNING",
                    "table": name,
                }
            )
        df = df.drop_duplicates(subset=dedup_cols, keep="last").reset_index(drop=True)

    drop_cols = [c for c in ["_raw_company_id", "_raw_year"] if c in df.columns]
    df = df.drop(columns=drop_cols)
    rejected = rows_in - len(df)
    result.record_audit(name, rows_in, len(df), rejected, time.time() - t0)
    logger.info("%s: %d in / %d out / %d rejected", name, rows_in, len(df), rejected)
    return df


def run_etl(
    data_dir: str = str(PROJECT_ROOT / "data"),
    db_path: str = str(PROJECT_ROOT / "data" / "nifty100.db"),
    output_dir: str = str(PROJECT_ROOT / "output"),
    skip_url_check: bool = True,
    url_sample_size: int = 25,
) -> LoadResult:
    data_dir = Path(data_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    result = LoadResult()

    # 1. companies (establishes valid_ids for every FK check downstream)
    companies_df, valid_ids = load_companies(data_dir, result)

    # 2. sectors early, to derive bank_ids for the DQ-06 carve-out
    sectors_df = load_simple_child(
        "sectors",
        data_dir / "supporting" / "sectors.xlsx",
        header=0,
        valid_ids=valid_ids,
        result=result,
    )
    bank_ids = set(
        sectors_df.loc[
            sectors_df["sub_sector"].isin(validator.BANK_SUBSECTORS), "company_id"
        ]
    )
    logger.info(
        "Identified %d bank tickers for DQ-06 carve-out: %s",
        len(bank_ids),
        sorted(bank_ids),
    )

    # 3. core time-series tables
    pl_df = load_timeseries("profitandloss", data_dir, valid_ids, bank_ids, result)
    bs_df = load_timeseries("balancesheet", data_dir, valid_ids, bank_ids, result)
    cf_df = load_timeseries("cashflow", data_dir, valid_ids, bank_ids, result)

    result.extend_violations(
        validator.check_dq16_coverage_check(valid_ids, pl_df, bs_df, cf_df),
        table="profitandloss+balancesheet+cashflow",
    )

    # 4. other core tables
    analysis_df = load_simple_child(
        "analysis",
        data_dir / "raw" / "analysis.xlsx",
        header=1,
        valid_ids=valid_ids,
        result=result,
    )
    prosandcons_df = load_simple_child(
        "prosandcons",
        data_dir / "raw" / "prosandcons.xlsx",
        header=1,
        valid_ids=valid_ids,
        result=result,
    )
    documents_df = load_simple_child(
        "documents",
        data_dir / "raw" / "documents.xlsx",
        header=1,
        valid_ids=valid_ids,
        result=result,
        year_col="Year",
        dedup_cols=["company_id", "Year"],
        rename={"Year": "Year", "Annual_Report": "annual_report"},
    )
    documents_df = documents_df.rename(columns={"Year": "year"})
    # Year here is a calendar year (int), not a fiscal period - re-cast
    # after normalize_year() forced it into 'YYYY-MM' shape.
    documents_df["year"] = documents_df["year"].str.slice(0, 4).astype(int)

    result.extend_violations(
        validator.check_dq13_url_validity(
            documents_df.rename(columns={"annual_report": "Annual_Report"}),
            live_check=not skip_url_check,
            sample_size=url_sample_size,
        ),
        table="documents",
    )

    # 5. remaining supplementary tables
    stock_prices_df = load_simple_child(
        "stock_prices",
        data_dir / "supporting" / "stock_prices.xlsx",
        header=0,
        valid_ids=valid_ids,
        result=result,
        year_col="date",
        dedup_cols=["company_id", "date"],
    )
    stock_prices_df["date"] = stock_prices_df["date"].apply(
        lambda v: f"{v[:7]}-01" if isinstance(v, str) else v
    )

    market_cap_df = load_simple_child(
        "market_cap",
        data_dir / "supporting" / "market_cap.xlsx",
        header=0,
        valid_ids=valid_ids,
        result=result,
        year_col="year",
        dedup_cols=["company_id", "year"],
    )
    market_cap_df["year"] = market_cap_df["year"].str.slice(0, 4).astype(int)

    fr_df = load_simple_child(
        "financial_ratios_reference",
        data_dir / "supporting" / "financial_ratios.xlsx",
        header=0,
        valid_ids=valid_ids,
        result=result,
        year_col="year",
        dedup_cols=["company_id", "year"],
    )

    peer_groups_df = load_simple_child(
        "peer_groups",
        data_dir / "supporting" / "peer_groups.xlsx",
        header=0,
        valid_ids=valid_ids,
        result=result,
        dedup_cols=["peer_group_name", "company_id"],
    )
    peer_groups_df["is_benchmark"] = peer_groups_df["is_benchmark"].astype(int)

    # 6. write SQLite database
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    Path(db_path).unlink(missing_ok=True)
    conn = sqlite3.connect(db_path)
    schema_sql = (
        Path(__file__).resolve().parent.parent.parent / "db" / "schema.sql"
    ).read_text()
    conn.executescript(schema_sql)

    table_map = {
        "companies": companies_df,
        "profitandloss": pl_df,
        "balancesheet": bs_df,
        "cashflow": cf_df,
        "analysis": analysis_df,
        "documents": documents_df,
        "prosandcons": prosandcons_df,
        "sectors": sectors_df,
        "stock_prices": stock_prices_df,
        "market_cap": market_cap_df,
        "financial_ratios_reference": fr_df,
        "peer_groups": peer_groups_df,
    }
    for table, df in table_map.items():
        df.to_sql(table, conn, if_exists="append", index=False)

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    conn.commit()

    # 7. write audit outputs
    pd.DataFrame(result.audit_rows).to_csv(output_dir / "load_audit.csv", index=False)
    pd.DataFrame(result.violations).to_csv(
        output_dir / "validation_failures.csv", index=False
    )

    logger.info("=" * 70)
    logger.info(
        "PRAGMA foreign_key_check violations: %d (must be 0)", len(fk_violations)
    )
    critical = sum(1 for v in result.violations if v["severity"] == "CRITICAL")
    warning = sum(1 for v in result.violations if v["severity"] == "WARNING")
    info = sum(1 for v in result.violations if v["severity"] == "INFO")
    logger.info(
        "Violations logged: %d CRITICAL, %d WARNING, %d INFO", critical, warning, info
    )
    for t, df in table_map.items():
        logger.info("  %-28s %d rows", t, len(df))
    conn.close()

    return result, fk_violations, table_map


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=str(PROJECT_ROOT / "data"))
    parser.add_argument("--db-path", default=str(PROJECT_ROOT / "data" / "nifty100.db"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "output"))
    parser.add_argument("--skip-url-check", action="store_true", default=True)
    args = parser.parse_args()

    run_etl(
        data_dir=args.data_dir,
        db_path=args.db_path,
        output_dir=args.output_dir,
        skip_url_check=args.skip_url_check,
    )
