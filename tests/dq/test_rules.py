"""DQ rule unit tests — Sprint 3, Day 21.

These didn't exist before this sprint — Sprint 1 built the 16 DQ rules
(src/etl/validator.py) plus one more discovered in Sprint 2 (DQ-07-EXT),
but only tested them indirectly by running the full ETL against the
real dataset. This sprint's ticket says "Run all 14 DQ rule unit tests"
as an exit criterion, which assumes they already exist — they didn't,
so writing them now. All 17 actual rules get a test (matching Sprint 1/2's
established pattern of testing what's actually built rather than
stopping at whatever number a given ticket states), each triggered on a
small crafted DataFrame designed to violate exactly that rule, verifying
both that the violation fires AND that the severity is correct.
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from etl import validator  # noqa: E402


def _df(rows, columns):
    return pd.DataFrame(rows, columns=columns)


def test_dq01_company_pk_uniqueness_triggers_on_duplicate():
    companies = _df([["TCS"], ["TCS"], ["INFY"]], ["id"])
    violations = validator.check_dq01_company_pk_uniqueness(companies)
    assert len(violations) >= 1
    assert violations[0]["severity"] == "CRITICAL"
    assert violations[0]["rule_id"] == "DQ-01"


def test_dq01_no_violation_on_clean_data():
    companies = _df([["TCS"], ["INFY"]], ["id"])
    assert validator.check_dq01_company_pk_uniqueness(companies) == []


def test_dq02_annual_pk_uniqueness_triggers_and_dedupes():
    df = _df(
        [["TCS", "2024-03", 100], ["TCS", "2024-03", 200]],
        ["company_id", "year", "sales"],
    )
    cleaned, violations = validator.check_dq02_annual_pk_uniqueness(df, "profitandloss")
    assert len(violations) >= 1
    assert violations[0]["severity"] == "CRITICAL"
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["sales"] == 200  # keeps last occurrence


def test_dq03_fk_integrity_rejects_orphan():
    df = _df([["TCS", "2024-03"], ["FAKECO", "2024-03"]], ["company_id", "year"])
    cleaned, violations = validator.check_dq03_fk_integrity(
        df, "profitandloss", {"TCS"}
    )
    assert len(violations) == 1
    assert violations[0]["severity"] == "CRITICAL"
    assert violations[0]["company_id"] == "FAKECO"
    assert len(cleaned) == 1
    assert "FAKECO" not in cleaned["company_id"].values


def test_dq04_balance_sheet_balance_flags_mismatch():
    bs = _df(
        [["TCS", "2024-03", 1000, 1200]],
        ["company_id", "year", "total_assets", "total_liabilities"],
    )
    violations = validator.check_dq04_balance_sheet_balance(bs)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"


def test_dq04_no_violation_within_tolerance():
    bs = _df(
        [["TCS", "2024-03", 1000, 1005]],
        ["company_id", "year", "total_assets", "total_liabilities"],
    )
    assert validator.check_dq04_balance_sheet_balance(bs) == []


def test_dq05_opm_cross_check_flags_mismatch():
    pl = _df(
        [["TCS", "2024-03", 1000, 250, 21.5]],
        ["company_id", "year", "sales", "operating_profit", "opm_percentage"],
    )
    violations = validator.check_dq05_opm_cross_check(pl)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"


def test_dq06_positive_sales_flags_non_bank_zero_sales():
    pl = _df([["FAKECO", "2024-03", 0]], ["company_id", "year", "sales"])
    violations = validator.check_dq06_positive_sales(pl, bank_ids=set())
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"


def test_dq06_bank_carveout_suppresses_flag():
    pl = _df([["HDFCBANK", "2024-03", 0]], ["company_id", "year", "sales"])
    violations = validator.check_dq06_positive_sales(pl, bank_ids={"HDFCBANK"})
    assert violations == []


def test_dq07_year_format_rejects_unparseable():
    df = _df(
        [["TCS", None]], ["company_id", "year"]
    )  # normalize_year already ran and returned None
    cleaned, violations = validator.check_dq07_year_format(df, "profitandloss")
    assert len(violations) == 1
    assert violations[0]["severity"] == "CRITICAL"
    assert len(cleaned) == 0


def test_dq07_year_format_accepts_valid():
    df = _df([["TCS", "2024-03"]], ["company_id", "year"])
    cleaned, violations = validator.check_dq07_year_format(df, "profitandloss")
    assert violations == []
    assert len(cleaned) == 1


def test_dq07ext_rejects_non_first_day_of_month():
    import datetime as dt

    df = _df([["TCS", dt.datetime(2026, 3, 13)]], ["company_id", "_raw_year"])
    df["year"] = df["_raw_year"].apply(lambda v: f"{v.year:04d}-{v.month:02d}")
    cleaned, violations = validator.check_dq07ext_suspicious_day_of_month(
        df, "cashflow"
    )
    assert len(violations) == 1
    assert violations[0]["severity"] == "CRITICAL"
    assert len(cleaned) == 0


def test_dq07ext_accepts_first_day_of_month():
    import datetime as dt

    df = _df([["TCS", dt.datetime(2026, 3, 1)]], ["company_id", "_raw_year"])
    df["year"] = "2026-03"
    _, violations = validator.check_dq07ext_suspicious_day_of_month(df, "cashflow")
    assert violations == []


def test_dq08_ticker_format_rejects_failed_normalisation():
    df = _df(
        [["TCS", None]], ["_raw_company_id", "company_id"]
    )  # normalize_ticker already returned None
    cleaned, violations = validator.check_dq08_ticker_format(df, "profitandloss")
    assert len(violations) == 1
    assert violations[0]["severity"] == "CRITICAL"
    assert len(cleaned) == 0


def test_dq09_net_cash_check_flags_and_recomputes():
    cf = _df(
        [["TCS", "2024-03", 100, -50, -20, 999]],
        [
            "company_id",
            "year",
            "operating_activity",
            "investing_activity",
            "financing_activity",
            "net_cash_flow",
        ],
    )
    cleaned, violations = validator.check_dq09_net_cash_check(cf)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"
    assert cleaned.iloc[0]["net_cash_flow"] == 30  # recomputed as CFO+CFI+CFF


def test_dq10_non_negative_fixed_assets_coerces():
    bs = _df([["TCS", "2024-03", -50]], ["company_id", "year", "fixed_assets"])
    cleaned, violations = validator.check_dq10_non_negative_fixed_assets(bs)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"
    assert cleaned.iloc[0]["fixed_assets"] == 0


def test_dq11_tax_rate_range_flags_out_of_range():
    pl = _df([["TCS", "2024-03", 85.0]], ["company_id", "year", "tax_percentage"])
    violations = validator.check_dq11_tax_rate_range(pl)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"


def test_dq12_dividend_payout_cap_flags_over_200():
    pl = _df([["TCS", "2024-03", 250.0]], ["company_id", "year", "dividend_payout"])
    violations = validator.check_dq12_dividend_payout_cap(pl)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"


def test_dq13_url_validity_skips_when_live_check_disabled():
    docs = _df(
        [["TCS", 2024, "https://example.com/report.pdf"]],
        ["company_id", "Year", "Annual_Report"],
    )
    violations = validator.check_dq13_url_validity(docs, live_check=False)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"
    assert "skipped" in violations[0]["issue"].lower()


def test_dq14_eps_sign_consistency_flags_mismatch():
    pl = _df([["TCS", "2024-03", 500, -5]], ["company_id", "year", "net_profit", "eps"])
    violations = validator.check_dq14_eps_sign_consistency(pl)
    assert len(violations) == 1
    assert violations[0]["severity"] == "WARNING"


def test_dq15_bse_balance_info_is_informational():
    bs = _df(
        [["TCS", "2024-03", 1000, 1000]],
        ["company_id", "year", "total_assets", "total_liabilities"],
    )
    violations = validator.check_dq15_bse_balance_info(bs)
    assert len(violations) == 1
    assert violations[0]["severity"] == "INFO"


def test_dq16_coverage_check_flags_thin_history():
    pl = _df([["FAKECO", "2024-03"], ["FAKECO", "2023-03"]], ["company_id", "year"])
    bs = pl.copy()
    cf = pl.copy()
    violations = validator.check_dq16_coverage_check({"FAKECO"}, pl, bs, cf)
    assert len(violations) == 3  # one per table (P&L, BS, CF), all < 5yr
    assert all(v["severity"] == "WARNING" for v in violations)


def test_all_17_rules_have_a_test():
    """Guard against silently adding a new DQ-XX rule without a test for it."""
    rule_functions = [name for name in dir(validator) if name.startswith("check_dq")]
    assert len(rule_functions) == 17
