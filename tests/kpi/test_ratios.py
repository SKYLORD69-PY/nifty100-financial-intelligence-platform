"""Unit tests for src/analytics/ratios.py — Sprint 2, Days 8-9."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from analytics import ratios  # noqa: E402


# ---------------------------------------------------------------------------
# Day 8 — Profitability
# ---------------------------------------------------------------------------
def test_npm_normal_case():
    assert ratios.net_profit_margin(net_profit=100, sales=1000) == pytest.approx(10.0)


def test_npm_zero_sales_returns_none():
    assert ratios.net_profit_margin(net_profit=100, sales=0) is None


def test_roe_normal_case():
    assert ratios.return_on_equity(
        net_profit=100, equity_capital=10, reserves=490
    ) == pytest.approx(20.0)


def test_roe_negative_equity_returns_none():
    assert (
        ratios.return_on_equity(net_profit=100, equity_capital=10, reserves=-500)
        is None
    )


def test_roe_zero_denominator_returns_none():
    assert ratios.return_on_equity(net_profit=100, equity_capital=0, reserves=0) is None


def test_roce_normal_case():
    # EBIT = 500 - 50 = 450; denom = 100+900+500 = 1500 -> 30%
    result = ratios.return_on_capital_employed(
        operating_profit=500,
        depreciation=50,
        equity_capital=100,
        reserves=900,
        borrowings=500,
    )
    assert result == pytest.approx(30.0)


def test_roce_nonpositive_denominator_returns_none():
    result = ratios.return_on_capital_employed(
        operating_profit=500,
        depreciation=50,
        equity_capital=0,
        reserves=0,
        borrowings=0,
    )
    assert result is None


def test_roa_zero_total_assets_returns_none():
    assert ratios.return_on_assets(net_profit=100, total_assets=0) is None


def test_roa_normal_case():
    assert ratios.return_on_assets(net_profit=100, total_assets=2000) == pytest.approx(
        5.0
    )


def test_opm_cross_check_mismatch_flagged():
    check = ratios.opm_cross_check(computed_opm=21.5, source_opm_pct=19.0)
    assert check.mismatch is True
    assert check.diff == pytest.approx(2.5)


def test_opm_cross_check_within_tolerance_not_flagged():
    check = ratios.opm_cross_check(computed_opm=21.5, source_opm_pct=21.2)
    assert check.mismatch is False


def test_roce_benchmark_flag_financials_uses_sector_median():
    assert (
        ratios.roce_benchmark_flag(18.0, "Financials", sector_median_roce=15.0)
        == "above_sector_median"
    )
    assert (
        ratios.roce_benchmark_flag(12.0, "Financials", sector_median_roce=15.0)
        == "below_sector_median"
    )


def test_roce_benchmark_flag_non_financials_uses_absolute_bands():
    assert (
        ratios.roce_benchmark_flag(30.0, "Information Technology", None) == "excellent"
    )
    assert ratios.roce_benchmark_flag(18.0, "Information Technology", None) == "good"
    assert (
        ratios.roce_benchmark_flag(5.0, "Information Technology", None)
        == "below_benchmark"
    )


# ---------------------------------------------------------------------------
# Day 9 — Leverage & efficiency
# ---------------------------------------------------------------------------
def test_de_debt_free_returns_zero_not_none():
    result = ratios.debt_to_equity(borrowings=0, equity_capital=10, reserves=500)
    assert result == 0.0
    assert result is not None


def test_de_normal_case():
    assert ratios.debt_to_equity(
        borrowings=250, equity_capital=100, reserves=400
    ) == pytest.approx(0.5)


def test_de_positive_borrowings_nonpositive_equity_returns_none():
    assert ratios.debt_to_equity(borrowings=100, equity_capital=0, reserves=-50) is None


def test_high_leverage_flag_true_for_non_financial_over_5x():
    assert ratios.high_leverage_flag(de_ratio=6.2, broad_sector="Materials") is True


def test_high_leverage_flag_suppressed_for_financials():
    assert ratios.high_leverage_flag(de_ratio=8.0, broad_sector="Financials") is False


def test_icr_interest_zero_returns_none():
    assert (
        ratios.interest_coverage(operating_profit=500, other_income=50, interest=0)
        is None
    )


def test_icr_normal_case():
    assert ratios.interest_coverage(
        operating_profit=500, other_income=50, interest=100
    ) == pytest.approx(5.5)


def test_icr_label_debt_free_when_none_and_interest_zero():
    assert ratios.icr_label(icr=None, interest=0) == "Debt Free"


def test_icr_label_formats_numeric_value():
    assert ratios.icr_label(icr=5.5, interest=100) == "5.50x"


def test_icr_warning_flag_below_1_5():
    assert ratios.icr_warning_flag(1.2) is True
    assert ratios.icr_warning_flag(2.0) is False


def test_net_debt_positive_when_borrowings_exceed_investments():
    assert ratios.net_debt(borrowings=500, investments=100) == 400


def test_net_debt_negative_means_net_cash_positive():
    assert ratios.net_debt(borrowings=100, investments=500) == -400


def test_asset_turnover_zero_total_assets_returns_none():
    assert ratios.asset_turnover(sales=1000, total_assets=0) is None


def test_asset_turnover_normal_case():
    assert ratios.asset_turnover(sales=1000, total_assets=500) == pytest.approx(2.0)
