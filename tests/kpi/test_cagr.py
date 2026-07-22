"""Unit tests for src/analytics/cagr.py — Sprint 2, Day 10."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from analytics import cagr  # noqa: E402


def test_normal_cagr_computation():
    # 100 -> 161.05 over 5 years is ~10% CAGR
    result = cagr.compute_cagr(start_value=100, end_value=161.05, n_years=5)
    assert result.flag is None
    assert result.value == pytest.approx(10.0, abs=0.01)


def test_decline_to_loss_flag():
    result = cagr.compute_cagr(start_value=100, end_value=-20, n_years=3)
    assert result.value is None
    assert result.flag == cagr.DECLINE_TO_LOSS


def test_turnaround_flag():
    result = cagr.compute_cagr(start_value=-100, end_value=200, n_years=5)
    assert result.value is None
    assert result.flag == cagr.TURNAROUND


def test_both_negative_flag():
    result = cagr.compute_cagr(start_value=-100, end_value=-50, n_years=3)
    assert result.value is None
    assert result.flag == cagr.BOTH_NEGATIVE


def test_zero_base_flag():
    result = cagr.compute_cagr(start_value=0, end_value=100, n_years=5)
    assert result.value is None
    assert result.flag == cagr.ZERO_BASE


def test_insufficient_flag_when_start_missing():
    result = cagr.compute_cagr(start_value=None, end_value=100, n_years=5)
    assert result.value is None
    assert result.flag == cagr.INSUFFICIENT


def test_insufficient_flag_when_end_missing():
    result = cagr.compute_cagr(start_value=100, end_value=None, n_years=5)
    assert result.flag == cagr.INSUFFICIENT


def test_insufficient_flag_when_n_years_zero():
    result = cagr.compute_cagr(start_value=100, end_value=150, n_years=0)
    assert result.flag == cagr.INSUFFICIENT


def test_positive_start_end_exactly_zero_computes_negative_100_pct():
    result = cagr.compute_cagr(start_value=100, end_value=0, n_years=5)
    assert result.flag is None
    assert result.value == pytest.approx(-100.0)


def test_negative_start_end_zero_treated_as_both_negative():
    result = cagr.compute_cagr(start_value=-100, end_value=0, n_years=5)
    assert result.flag == cagr.BOTH_NEGATIVE


def test_shift_fy_preserves_fiscal_month():
    assert cagr._shift_fy("2024-03", 5) == "2019-03"
    assert cagr._shift_fy("2022-12", 3) == "2019-12"


def test_cagr_for_window_normal_lookup():
    series = {"2019-03": 100, "2024-03": 161.05}
    result = cagr.cagr_for_window(series, end_year="2024-03", n_years=5)
    assert result.flag is None
    assert result.value == pytest.approx(10.0, abs=0.01)


def test_cagr_for_window_missing_start_year_is_insufficient():
    series = {"2024-03": 161.05}  # no 2019-03 entry — company too young / gap
    result = cagr.cagr_for_window(series, end_year="2024-03", n_years=5)
    assert result.flag == cagr.INSUFFICIENT


def test_cagr_for_window_missing_end_year_is_insufficient():
    series = {"2019-03": 100}
    result = cagr.cagr_for_window(series, end_year="2024-03", n_years=5)
    assert result.flag == cagr.INSUFFICIENT
