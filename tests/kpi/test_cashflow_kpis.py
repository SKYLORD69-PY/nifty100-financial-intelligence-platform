"""Unit tests for src/analytics/cashflow_kpis.py — Sprint 2, Day 11."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from analytics import cashflow_kpis as cfk  # noqa: E402


def test_free_cash_flow_negative_allowed():
    assert cfk.free_cash_flow(operating_activity=100, investing_activity=-300) == -200


def test_cfo_quality_high_quality_label():
    # ratios: 500/400=1.25, 480/380=1.26 -> avg > 1.0
    result = cfk.cfo_quality_score([(500, 400), (480, 380)])
    assert result.label == "High Quality"
    assert result.score > 1.0


def test_cfo_quality_accrual_risk_label():
    # ratios: 100/400=0.25, 90/380=0.24 -> avg < 0.5
    result = cfk.cfo_quality_score([(100, 400), (90, 380)])
    assert result.label == "Accrual Risk"


def test_cfo_quality_excludes_zero_pat_years():
    # one undefined year (PAT=0) should be dropped, not poison the average
    result = cfk.cfo_quality_score([(500, 400), (999, 0)])
    assert result.score == pytest.approx(1.25)


def test_cfo_quality_no_valid_years_returns_none():
    result = cfk.cfo_quality_score([(999, 0)])
    assert result.score is None
    assert result.label == "Insufficient Data"


def test_capex_intensity_asset_light():
    result = cfk.capex_intensity(investing_activity=-20, sales=1000)
    assert result.pct == pytest.approx(2.0)
    assert result.label == "Asset Light"


def test_capex_intensity_capital_intensive():
    result = cfk.capex_intensity(investing_activity=-150, sales=1000)
    assert result.pct == pytest.approx(15.0)
    assert result.label == "Capital Intensive"


def test_capex_intensity_zero_sales_returns_none():
    result = cfk.capex_intensity(investing_activity=-20, sales=0)
    assert result.pct is None


def test_fcf_conversion_rate_zero_operating_profit_returns_none():
    assert cfk.fcf_conversion_rate(fcf=100, operating_profit=0) is None


def test_fcf_conversion_rate_normal_case():
    assert cfk.fcf_conversion_rate(fcf=60, operating_profit=100) == pytest.approx(60.0)


def test_capital_allocation_reinvestor_when_cfo_pat_not_high():
    result = cfk.classify_capital_allocation(
        cfo=100, cfi=-50, cff=-20, cfo_pat_ratio=0.8
    )
    assert result.pattern_label == "Reinvestor"


def test_capital_allocation_shareholder_returns_when_cfo_pat_high():
    result = cfk.classify_capital_allocation(
        cfo=100, cfi=-50, cff=-20, cfo_pat_ratio=1.3
    )
    assert result.pattern_label == "Shareholder Returns"


def test_capital_allocation_distress_signal():
    result = cfk.classify_capital_allocation(cfo=-50, cfi=30, cff=40)
    assert result.pattern_label == "Distress Signal"


def test_capital_allocation_pre_revenue():
    result = cfk.classify_capital_allocation(cfo=-10, cfi=-30, cff=-5)
    assert result.pattern_label == "Pre-Revenue"


def test_capital_allocation_uncategorised_when_component_missing():
    result = cfk.classify_capital_allocation(cfo=None, cfi=-50, cff=-20)
    assert result.pattern_label == "Uncategorised"


def test_capital_allocation_uncategorised_when_component_is_nan_not_none():
    # Regression test: None silently becomes float('nan') when it round-trips
    # through a pandas DataFrame (list-of-dicts -> pd.DataFrame -> .iterrows()),
    # and `nan is None` is False in Python. A sign function that only checks
    # `is None` will misclassify every NaN as a real +/- sign instead of the
    # missing-data sentinel. This bit us for real in the Sprint 2 engine —
    # ~100 rows with genuinely missing cash flow data got fabricated pattern
    # labels like "Pre-Revenue" instead of "Uncategorised".
    nan = float("nan")
    result = cfk.classify_capital_allocation(cfo=nan, cfi=nan, cff=nan)
    assert result.pattern_label == "Uncategorised"
    assert result.cfo_sign == "0"
