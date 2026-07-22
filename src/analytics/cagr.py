"""CAGR engine — Sprint 2, Day 10.

Handles all 6 documented edge cases. `compute_cagr()` is the pure,
unit-testable core; `cagr_for_window()` sits one level up and does the
year-arithmetic lookup (find the value from N years before a given
fiscal year end) that the engine module needs when walking a company's
full time series.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

DECLINE_TO_LOSS = "DECLINE_TO_LOSS"
TURNAROUND = "TURNAROUND"
BOTH_NEGATIVE = "BOTH_NEGATIVE"
ZERO_BASE = "ZERO_BASE"
INSUFFICIENT = "INSUFFICIENT"


class CagrResult(NamedTuple):
    value: Optional[float]
    flag: Optional[str]  # None means "computed successfully, no flag"


def compute_cagr(
    start_value: Optional[float], end_value: Optional[float], n_years: int
) -> CagrResult:
    """((end/start)^(1/n) - 1) * 100, with the 6 edge cases from Day 10:

    start None/missing or end None/missing or n<=0  -> None, INSUFFICIENT
    start == 0                                        -> None, ZERO_BASE
    start > 0, end >= 0                                -> computed normally
    start > 0, end < 0                                 -> None, DECLINE_TO_LOSS
    start < 0, end > 0                                  -> None, TURNAROUND
    start < 0, end <= 0                                  -> None, BOTH_NEGATIVE
    """
    if start_value is None or end_value is None or n_years is None or n_years <= 0:
        return CagrResult(None, INSUFFICIENT)
    if start_value == 0:
        return CagrResult(None, ZERO_BASE)
    if start_value > 0:
        if end_value >= 0:
            cagr = ((end_value / start_value) ** (1.0 / n_years) - 1) * 100
            return CagrResult(cagr, None)
        return CagrResult(None, DECLINE_TO_LOSS)
    # start_value < 0
    if end_value > 0:
        return CagrResult(None, TURNAROUND)
    return CagrResult(None, BOTH_NEGATIVE)


def _shift_fy(year_str: str, n_years: int) -> str:
    """'2024-03' shifted by -5 -> '2019-03'. Fiscal-year-end month is
    preserved since it's a per-company constant (Mar/Dec/Jun close)."""
    yyyy, mm = year_str.split("-")
    return f"{int(yyyy) - n_years:04d}-{mm}"


def cagr_for_window(
    series: dict[str, float], end_year: str, n_years: int
) -> CagrResult:
    """Look up the value N years before `end_year` in a {year: value}
    series for one company/metric, and compute the windowed CAGR.
    Missing start year (gap in history, or company too young) -> INSUFFICIENT.
    """
    if end_year not in series:
        return CagrResult(None, INSUFFICIENT)
    start_year = _shift_fy(end_year, n_years)
    start_value = series.get(start_year)
    end_value = series.get(end_year)
    return compute_cagr(start_value, end_value, n_years)
