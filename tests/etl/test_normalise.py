"""Unit tests for src/etl/normaliser.py.

Covers the documented ETL edge cases (project doc Section 23) plus the
real messy values found in the actual raw Excel files during Sprint 1
data profiling ('Mar 2016 9m', 'Mar 2023 15', 'TTM', 2024.5, orphan
tickers with hyphens/ampersands).
"""

import datetime as dt
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from etl.normaliser import normalize_ticker, normalize_year  # noqa: E402

# ---------------------------------------------------------------------------
# normalize_year — 24 cases
# ---------------------------------------------------------------------------
YEAR_CASES = [
    # (raw, expected, case_id)
    ("Mar-23", "2023-03", "mar_dash_yy"),
    ("Mar 23", "2023-03", "mar_space_yy"),
    ("March-2023", "2023-03", "march_full_dash_yyyy"),
    ("March 2023", "2023-03", "march_full_space_yyyy"),
    (2023, "2023-03", "bare_int_year"),
    ("FY23", "2023-03", "fy_prefix_short"),
    ("FY2023", "2023-03", "fy_prefix_full"),
    ("Dec-22", "2022-12", "dec_year_end_company"),
    ("Jun-23", "2023-06", "jun_year_end_bank"),
    ("Sep-19", "2019-09", "sep_year_end"),
    ("2023-03", "2023-03", "already_normalised_passthrough"),
    ("xyz", None, "garbage_parse_error"),
    ("", None, "empty_string"),
    (None, None, "none_input"),
    (float("nan"), None, "nan_float"),
    (pd.Timestamp("2023-03-31"), "2023-03", "pandas_timestamp"),
    (dt.date(2023, 3, 31), "2023-03", "python_date"),
    (dt.datetime(2016, 12, 1), "2016-12", "python_datetime"),
    ("TTM", "TTM", "ttm_sentinel_upper"),
    ("ttm", "TTM", "ttm_sentinel_lower"),
    (2024.5, "2024-03", "stray_float_year_truncated"),
    ("Mar 2016 9m", "2016-03", "real_data_trailing_period_marker"),
    ("Mar 2023 15", "2023-03", "real_data_trailing_row_id"),
    (1989, None, "below_supported_range"),
    (1990, "1990-03", "lower_range_boundary"),
    (2035, "2035-03", "upper_range_boundary"),
    (2036, None, "above_supported_range"),
]


@pytest.mark.parametrize(
    "raw,expected,case_id", YEAR_CASES, ids=[c[2] for c in YEAR_CASES]
)
def test_normalize_year(raw, expected, case_id):
    result = normalize_year(raw)
    if expected is None:
        assert result is None, f"[{case_id}] expected None, got {result!r}"
    else:
        assert result == expected, f"[{case_id}] expected {expected!r}, got {result!r}"


# ---------------------------------------------------------------------------
# normalize_ticker — 17 cases
# ---------------------------------------------------------------------------
TICKER_CASES = [
    ("TCS", "TCS", "already_upper"),
    ("tcs", "TCS", "lowercase_upcast"),
    (" TCS ", "TCS", "strip_both_sides"),
    ("BAJAJ-AUTO", "BAJAJ-AUTO", "hyphenated_ticker"),
    ("M&M", "M&M", "ampersand_ticker"),
    ("bajaj-auto", "BAJAJ-AUTO", "hyphenated_lowercase"),
    (None, None, "none_input"),
    (float("nan"), None, "nan_float"),
    ("", None, "empty_string"),
    ("   ", None, "whitespace_only"),
    ("A", None, "too_short_1_char"),
    ("AB", "AB", "min_length_2_boundary"),
    ("THISISAVERYLONGTICKERNAME", None, "too_long_over_12"),
    ("ABCDEFGHIJKL", "ABCDEFGHIJKL", "max_length_12_boundary"),
    ("nan", None, "literal_nan_string_treated_as_missing"),
    ("reliance ", "RELIANCE", "trailing_space_lowercase"),
    ("Zomato", "ZOMATO", "mixed_case"),
]


@pytest.mark.parametrize(
    "raw,expected,case_id", TICKER_CASES, ids=[c[2] for c in TICKER_CASES]
)
def test_normalize_ticker(raw, expected, case_id):
    result = normalize_ticker(raw)
    assert result == expected, f"[{case_id}] expected {expected!r}, got {result!r}"


def test_year_case_count_meets_minimum():
    assert len(YEAR_CASES) >= 20


def test_ticker_case_count_meets_minimum():
    assert len(TICKER_CASES) >= 15
