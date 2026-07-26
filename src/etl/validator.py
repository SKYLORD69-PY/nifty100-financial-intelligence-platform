"""Data quality validator implementing rules DQ-01 through DQ-16.

Rule definitions follow the project spec, Section 14 (Data Quality Rules).
Each check function returns a list of violation dicts with the schema:

    {
        "rule_id": "DQ-XX",
        "company_id": str | None,
        "year": str | None,
        "field": str,
        "issue": str,
        "severity": "CRITICAL" | "WARNING" | "INFO",
    }

Checks that can programmatically fix or reject data (dedup, FK reject,
year-format reject, fixed-asset coercion) return a tuple of
(cleaned_dataframe, violations) so the loader can apply the correction
and still keep a full audit trail. Checks that only flag for analyst
review return violations only and leave the row in place.

NOTE on DQ-13 (Annual Report URL validity): the reference implementation
below performs a live `requests.head()` check as specified. In this
sandboxed execution environment, outbound network access is restricted
to package registries (pypi/npm/github) and does NOT include
bseindia.com, so live checks will fail with a connection error rather
than a real 404. Those cases are logged with severity WARNING and a
distinct issue message ("URL check skipped - network unavailable in
this environment") rather than being silently reported as passing, so
the audit trail stays honest. Running this same code from a machine
with normal internet access will perform the real check.
"""

from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

BANK_SUBSECTORS = {"Private Banks", "Public Sector Banks"}
FINANCIALS_BROAD_SECTOR = "Financials"


def _violation(rule_id, company_id, year, field, issue, severity) -> dict:
    return {
        "rule_id": rule_id,
        "company_id": company_id,
        "year": year,
        "field": field,
        "issue": issue,
        "severity": severity,
    }


# ---------------------------------------------------------------------------
# DQ-01 Company PK Uniqueness — CRITICAL — halt load on failure
# ---------------------------------------------------------------------------
def check_dq01_company_pk_uniqueness(companies: pd.DataFrame) -> list[dict]:
    violations = []
    if len(companies) != companies["id"].nunique():
        dupes = companies["id"][companies["id"].duplicated(keep=False)].unique()
        for tid in dupes:
            violations.append(
                _violation(
                    "DQ-01",
                    tid,
                    None,
                    "id",
                    "Duplicate primary key in companies table",
                    "CRITICAL",
                )
            )
    return violations


# ---------------------------------------------------------------------------
# DQ-02 Annual PK Uniqueness — CRITICAL — dedupe, keep last occurrence
# ---------------------------------------------------------------------------
def check_dq02_annual_pk_uniqueness(
    df: pd.DataFrame, table_name: str
) -> tuple[pd.DataFrame, list[dict]]:
    violations = []
    dupe_mask = df.duplicated(subset=["company_id", "year"], keep=False)
    if dupe_mask.any():
        for _, row in df[dupe_mask].iterrows():
            violations.append(
                _violation(
                    "DQ-02",
                    row["company_id"],
                    row["year"],
                    "(company_id, year)",
                    f"Duplicate annual record in {table_name}; keeping last occurrence",
                    "CRITICAL",
                )
            )
    cleaned = df.drop_duplicates(
        subset=["company_id", "year"], keep="last"
    ).reset_index(drop=True)
    return cleaned, violations


# ---------------------------------------------------------------------------
# DQ-03 FK Integrity — CRITICAL — reject orphan rows
# ---------------------------------------------------------------------------
def check_dq03_fk_integrity(
    df: pd.DataFrame, table_name: str, valid_ids: set
) -> tuple[pd.DataFrame, list[dict]]:
    violations = []
    orphan_mask = ~df["company_id"].isin(valid_ids)
    if orphan_mask.any():
        for _, row in df[orphan_mask].iterrows():
            violations.append(
                _violation(
                    "DQ-03",
                    row["company_id"],
                    row.get("year"),
                    "company_id",
                    f"Orphan company_id in {table_name} — not present in companies.id; row rejected",
                    "CRITICAL",
                )
            )
    return df[~orphan_mask].reset_index(drop=True), violations


# ---------------------------------------------------------------------------
# DQ-04 Balance Sheet Balance — WARNING — flag only
# ---------------------------------------------------------------------------
def check_dq04_balance_sheet_balance(bs: pd.DataFrame) -> list[dict]:
    violations = []
    valid = bs[(bs["total_assets"].notna()) & (bs["total_assets"] != 0)]
    diff_pct = (valid["total_assets"] - valid["total_liabilities"]).abs() / valid[
        "total_assets"
    ]
    bad = valid[diff_pct >= 0.01]
    for _, row in bad.iterrows():
        violations.append(
            _violation(
                "DQ-04",
                row["company_id"],
                row["year"],
                "total_assets/total_liabilities",
                "Balance sheet does not balance within 1% tolerance",
                "WARNING",
            )
        )
    return violations


# ---------------------------------------------------------------------------
# DQ-05 OPM Cross-Check — WARNING — flag only
# ---------------------------------------------------------------------------
def check_dq05_opm_cross_check(pl: pd.DataFrame) -> list[dict]:
    violations = []
    valid = pl[
        (pl["sales"].notna()) & (pl["sales"] != 0) & (pl["opm_percentage"].notna())
    ]
    computed_opm = (valid["operating_profit"] / valid["sales"]) * 100
    diff = (valid["opm_percentage"] - computed_opm).abs()
    bad = valid[diff >= 1.0]
    for _, row in bad.iterrows():
        violations.append(
            _violation(
                "DQ-05",
                row["company_id"],
                row["year"],
                "opm_percentage",
                "Source opm_percentage diverges from computed OPM by >=1.0pp",
                "WARNING",
            )
        )
    return violations


# ---------------------------------------------------------------------------
# DQ-06 Positive Sales — WARNING — flag non-bank companies with sales <= 0
# ---------------------------------------------------------------------------
def check_dq06_positive_sales(pl: pd.DataFrame, bank_ids: set) -> list[dict]:
    violations = []
    non_bank = pl[~pl["company_id"].isin(bank_ids)]
    bad = non_bank[non_bank["sales"] <= 0]
    for _, row in bad.iterrows():
        violations.append(
            _violation(
                "DQ-06",
                row["company_id"],
                row["year"],
                "sales",
                "Non-bank company with sales <= 0; excluded from growth CAGR",
                "WARNING",
            )
        )
    return violations


# ---------------------------------------------------------------------------
# DQ-07 Year Format — CRITICAL — reject rows that don't match YYYY-MM after normalisation
# ---------------------------------------------------------------------------
def check_dq07_year_format(
    df: pd.DataFrame,
    table_name: str,
    year_col: str = "year",
    raw_year_col: str = "_raw_year",
) -> tuple[pd.DataFrame, list[dict]]:
    import re

    violations = []
    pattern = re.compile(r"^\d{4}-\d{2}$")
    valid_mask = df[year_col].apply(
        lambda v: isinstance(v, str) and bool(pattern.match(v))
    )
    invalid = df[~valid_mask]
    for _, row in invalid.iterrows():
        raw_val = row.get(raw_year_col, row.get(year_col))
        if row.get(year_col) == "TTM":
            issue = "Non-fiscal-year period label (TTM) — not a parse error, excluded from annual time-series table"
        else:
            issue = f"Unparseable year/period value (raw={raw_val!r}) — row rejected"
        violations.append(
            _violation(
                "DQ-07", row.get("company_id"), raw_val, "year", issue, "CRITICAL"
            )
        )
    return df[valid_mask].reset_index(drop=True), violations


# ---------------------------------------------------------------------------
# DQ-07-EXT Suspicious day-of-month — CRITICAL — reject rows discovered in
# Sprint 2 while building the ratio engine: TCS's raw cashflow.xlsx contains
# 12 rows dated 2026-03-13 through 2026-03-24 (sequential DAYS, not annual
# fiscal year-ends). Every other datetime entry across all three time-series
# tables has day-of-month == 1 (representing "first calendar day of the
# fiscal period"), so day != 1 is a strong, cheap signal of corrupted/
# placeholder rows rather than a genuine reporting date. Without this check
# these 12 rows collapse under ordinary DQ-02 dedup into a single row that
# LOOKS like a normal, valid 2026-03 entry but whose figures are garbage.
# This must run on the RAW value before normalize_year() strips the day
# component, since the post-normalisation string looks fine either way.
# ---------------------------------------------------------------------------
def check_dq07ext_suspicious_day_of_month(
    df: pd.DataFrame, table_name: str, raw_year_col: str = "_raw_year"
) -> tuple[pd.DataFrame, list[dict]]:
    import datetime as _dt

    import pandas as _pd

    violations = []

    def _is_suspicious(v):
        if isinstance(v, (_pd.Timestamp, _dt.datetime, _dt.date)):
            return v.day != 1
        return False

    bad_mask = df[raw_year_col].apply(_is_suspicious)
    for _, row in df[bad_mask].iterrows():
        violations.append(
            _violation(
                "DQ-07-EXT",
                row.get("company_id"),
                row.get(raw_year_col),
                "year",
                f"Suspected corrupted row in {table_name}: raw date "
                f"{row.get(raw_year_col)} has day-of-month != 1, unlike every "
                f"other entry in this dataset; rejected rather than silently "
                f"normalised into a fake annual record",
                "CRITICAL",
            )
        )
    return df[~bad_mask].reset_index(drop=True), violations


# ---------------------------------------------------------------------------
# DQ-08 Ticker Format — CRITICAL — normalised silently by normalize_ticker();
# rows where normalisation returned None (out-of-range length) are rejected here.
# ---------------------------------------------------------------------------
def check_dq08_ticker_format(
    df: pd.DataFrame, table_name: str, raw_col: str = "_raw_company_id"
) -> tuple[pd.DataFrame, list[dict]]:
    violations = []
    bad_mask = df["company_id"].isna()
    for _, row in df[bad_mask].iterrows():
        violations.append(
            _violation(
                "DQ-08",
                row.get(raw_col),
                row.get("year"),
                "company_id",
                f"Ticker in {table_name} failed normalisation (null/empty/out-of-range length); row rejected",
                "CRITICAL",
            )
        )
    return df[~bad_mask].reset_index(drop=True), violations


# ---------------------------------------------------------------------------
# DQ-09 Net Cash Check — WARNING — flag, recompute net_cash_flow from components
# ---------------------------------------------------------------------------
def check_dq09_net_cash_check(cf: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    violations = []
    cf = cf.copy()
    components_sum = (
        cf["operating_activity"] + cf["investing_activity"] + cf["financing_activity"]
    )
    diff = (cf["net_cash_flow"] - components_sum).abs()
    bad_mask = diff > 10
    for _, row in cf[bad_mask].iterrows():
        violations.append(
            _violation(
                "DQ-09",
                row["company_id"],
                row["year"],
                "net_cash_flow",
                "net_cash_flow does not match CFO+CFI+CFF within Rs 10 Cr tolerance; recomputed from components",
                "WARNING",
            )
        )
    cf.loc[bad_mask, "net_cash_flow"] = components_sum[bad_mask]
    return cf, violations


# ---------------------------------------------------------------------------
# DQ-10 Non-Negative Fixed Assets — WARNING — coerce negative to 0
# ---------------------------------------------------------------------------
def check_dq10_non_negative_fixed_assets(
    bs: pd.DataFrame,
) -> tuple[pd.DataFrame, list[dict]]:
    violations = []
    bs = bs.copy()
    bad_mask = bs["fixed_assets"] < 0
    for _, row in bs[bad_mask].iterrows():
        violations.append(
            _violation(
                "DQ-10",
                row["company_id"],
                row["year"],
                "fixed_assets",
                f"Negative fixed_assets ({row['fixed_assets']}) coerced to 0",
                "WARNING",
            )
        )
    bs.loc[bad_mask, "fixed_assets"] = 0
    return bs, violations


# ---------------------------------------------------------------------------
# DQ-11 Tax Rate Range — WARNING — flag out-of-range [0, 60]
# ---------------------------------------------------------------------------
def check_dq11_tax_rate_range(pl: pd.DataFrame) -> list[dict]:
    violations = []
    valid = pl[pl["tax_percentage"].notna()]
    bad = valid[(valid["tax_percentage"] < 0) | (valid["tax_percentage"] > 60)]
    for _, row in bad.iterrows():
        violations.append(
            _violation(
                "DQ-11",
                row["company_id"],
                row["year"],
                "tax_percentage",
                f"tax_percentage {row['tax_percentage']} outside [0, 60] range",
                "WARNING",
            )
        )
    return violations


# ---------------------------------------------------------------------------
# DQ-12 Dividend Payout Cap — WARNING — flag > 200%
# ---------------------------------------------------------------------------
def check_dq12_dividend_payout_cap(pl: pd.DataFrame) -> list[dict]:
    violations = []
    valid = pl[pl["dividend_payout"].notna()]
    bad = valid[valid["dividend_payout"] > 200]
    for _, row in bad.iterrows():
        violations.append(
            _violation(
                "DQ-12",
                row["company_id"],
                row["year"],
                "dividend_payout",
                f"dividend_payout {row['dividend_payout']}% > 200%, likely data entry error",
                "WARNING",
            )
        )
    return violations


# ---------------------------------------------------------------------------
# DQ-13 URL Validity — WARNING — live HEAD check where network allows
# ---------------------------------------------------------------------------
def check_dq13_url_validity(
    documents: pd.DataFrame, live_check: bool = True, sample_size: Optional[int] = None
) -> list[dict]:
    violations = []
    rows = documents[documents["Annual_Report"].notna()]
    if sample_size:
        rows = rows.sample(min(sample_size, len(rows)), random_state=42)

    if not live_check:
        for _, row in rows.iterrows():
            violations.append(
                _violation(
                    "DQ-13",
                    row["company_id"],
                    row.get("year", row.get("Year")),
                    "Annual_Report",
                    "URL check skipped - live_check disabled for this run",
                    "WARNING",
                )
            )
        return violations

    try:
        import requests
    except ImportError:
        for _, row in rows.iterrows():
            violations.append(
                _violation(
                    "DQ-13",
                    row["company_id"],
                    row.get("year", row.get("Year")),
                    "Annual_Report",
                    "URL check skipped - requests library unavailable",
                    "WARNING",
                )
            )
        return violations

    for _, row in rows.iterrows():
        url = row["Annual_Report"]
        try:
            resp = requests.head(url, timeout=5, allow_redirects=True)
            if resp.status_code != 200:
                violations.append(
                    _violation(
                        "DQ-13",
                        row["company_id"],
                        row.get("year", row.get("Year")),
                        "Annual_Report",
                        f"URL returned HTTP {resp.status_code}",
                        "WARNING",
                    )
                )
        except Exception as exc:  # noqa: BLE001 - network can fail many ways
            violations.append(
                _violation(
                    "DQ-13",
                    row["company_id"],
                    row.get("year", row.get("Year")),
                    "Annual_Report",
                    f"URL check skipped - network unavailable in this environment ({type(exc).__name__})",
                    "WARNING",
                )
            )
    return violations


# ---------------------------------------------------------------------------
# DQ-14 EPS Sign Consistency — WARNING — flag mismatch
# ---------------------------------------------------------------------------
def check_dq14_eps_sign_consistency(pl: pd.DataFrame) -> list[dict]:
    violations = []
    valid = pl[pl["eps"].notna() & pl["net_profit"].notna()]
    bad = valid[(valid["net_profit"] > 0) & (valid["eps"] <= 0)]
    for _, row in bad.iterrows():
        violations.append(
            _violation(
                "DQ-14",
                row["company_id"],
                row["year"],
                "eps",
                f"net_profit > 0 ({row['net_profit']}) but eps <= 0 ({row['eps']})",
                "WARNING",
            )
        )
    return violations


# ---------------------------------------------------------------------------
# DQ-15 BSE/ASE Balance (ext.) — INFO — informational counter only
# ---------------------------------------------------------------------------
def check_dq15_bse_balance_info(bs: pd.DataFrame) -> list[dict]:
    violations = []
    valid = bs[bs["total_assets"].notna()]
    exact_match = valid[valid["total_assets"] == valid["total_liabilities"]]
    violations.append(
        _violation(
            "DQ-15",
            None,
            None,
            "total_assets/total_liabilities",
            f"{len(exact_match)} of {len(valid)} rows balance exactly (informational only)",
            "INFO",
        )
    )
    return violations


# ---------------------------------------------------------------------------
# DQ-16 Coverage Check — WARNING — flag companies with < 5 years history
# ---------------------------------------------------------------------------
def check_dq16_coverage_check(
    valid_ids: set, pl: pd.DataFrame, bs: pd.DataFrame, cf: pd.DataFrame
) -> list[dict]:
    violations = []
    for name, df in [("profitandloss", pl), ("balancesheet", bs), ("cashflow", cf)]:
        counts = df.groupby("company_id").size()
        for cid in valid_ids:
            n = int(counts.get(cid, 0))
            if n < 5:
                violations.append(
                    _violation(
                        "DQ-16",
                        cid,
                        None,
                        f"{name}.year_coverage",
                        f"Only {n} year(s) of {name} history (< 5yr minimum); "
                        f"excluded from CAGR if < 3yr",
                        "WARNING",
                    )
                )
    return violations
