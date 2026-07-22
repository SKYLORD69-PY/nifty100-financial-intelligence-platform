"""Profitability, leverage, and efficiency ratio functions.

Sprint 2, Days 8-9. Every function is a pure, row-level calculation
(no DataFrame dependency) so it's directly unit-testable; the engine
module applies these across the full company-year universe.

Formula source: project spec Section 13 (KPI Reference) + Sprint 2
ticket Days 8-9. Where the two disagree on a threshold, the Sprint 2
ticket wins since it's the more recent instruction.
"""

from __future__ import annotations

from typing import NamedTuple, Optional


# ---------------------------------------------------------------------------
# Day 8 — Profitability ratios
# ---------------------------------------------------------------------------
def net_profit_margin(net_profit: float, sales: float) -> Optional[float]:
    """net_profit / sales * 100. None if sales == 0 (undefined ratio)."""
    if sales is None or sales == 0:
        return None
    return (net_profit / sales) * 100


def operating_profit_margin(operating_profit: float, sales: float) -> Optional[float]:
    """operating_profit / sales * 100. None if sales == 0."""
    if sales is None or sales == 0:
        return None
    return (operating_profit / sales) * 100


class OpmCrossCheck(NamedTuple):
    computed_opm: Optional[float]
    source_opm: Optional[float]
    diff: Optional[float]
    mismatch: bool  # True if |diff| > 1.0 percentage point


def opm_cross_check(
    computed_opm: Optional[float], source_opm_pct: Optional[float]
) -> OpmCrossCheck:
    """Compare computed OPM against the source opm_percentage field.

    Mirrors DQ-05 from Sprint 1, but at the ratio-engine layer so Sprint 2
    has its own record independent of the ETL validator's log.
    """
    if computed_opm is None or source_opm_pct is None:
        return OpmCrossCheck(computed_opm, source_opm_pct, None, False)
    diff = abs(computed_opm - source_opm_pct)
    return OpmCrossCheck(computed_opm, source_opm_pct, diff, diff > 1.0)


def return_on_equity(
    net_profit: float, equity_capital: float, reserves: float
) -> Optional[float]:
    """net_profit / (equity_capital + reserves) * 100. None if denominator <= 0."""
    denom = (equity_capital or 0) + (reserves or 0)
    if denom <= 0:
        return None
    return (net_profit / denom) * 100


def ebit(operating_profit: float, depreciation: Optional[float]) -> float:
    """EBIT = operating_profit - depreciation. Missing depreciation treated as 0
    (a genuine data gap for some company-years, not a reason to null out EBIT)."""
    return operating_profit - (depreciation or 0)


def return_on_capital_employed(
    operating_profit: float,
    depreciation: Optional[float],
    equity_capital: float,
    reserves: float,
    borrowings: float,
) -> Optional[float]:
    """EBIT / (equity + reserves + borrowings) * 100. None if denominator <= 0."""
    denom = (equity_capital or 0) + (reserves or 0) + (borrowings or 0)
    if denom <= 0:
        return None
    return (ebit(operating_profit, depreciation) / denom) * 100


def roce_benchmark_flag(
    roce: Optional[float], broad_sector: str, sector_median_roce: Optional[float]
) -> Optional[str]:
    """Sector-relative benchmark for Financials (Day 8: "use sector-relative
    ROCE benchmark instead of absolute threshold" — the ticket doesn't give
    exact sector-relative cutoffs, so this implements the specified
    *mechanism* (compare to sector median rather than a fixed number) as a
    two-band flag. Non-financials use the absolute bands from the master
    spec's KPI Reference table (>15%=good, >25%=excellent).
    """
    if roce is None:
        return None
    if broad_sector == "Financials":
        if sector_median_roce is None:
            return None
        return (
            "above_sector_median"
            if roce >= sector_median_roce
            else "below_sector_median"
        )
    if roce > 25:
        return "excellent"
    if roce > 15:
        return "good"
    return "below_benchmark"


def return_on_assets(net_profit: float, total_assets: float) -> Optional[float]:
    """net_profit / total_assets * 100. None if total_assets == 0."""
    if total_assets is None or total_assets == 0:
        return None
    return (net_profit / total_assets) * 100


# ---------------------------------------------------------------------------
# Day 9 — Leverage & efficiency ratios
# ---------------------------------------------------------------------------
def debt_to_equity(
    borrowings: float, equity_capital: float, reserves: float
) -> Optional[float]:
    """borrowings / (equity_capital + reserves).

    Explicitly returns 0 (not None) when borrowings == 0, per the ticket —
    a debt-free company has a well-defined D/E of zero regardless of the
    equity figure. Only returns None when borrowings > 0 but the equity
    base is non-positive, where the ratio is genuinely undefined.
    """
    if borrowings == 0:
        return 0.0
    denom = (equity_capital or 0) + (reserves or 0)
    if denom <= 0:
        return None
    return borrowings / denom


def high_leverage_flag(de_ratio: Optional[float], broad_sector: str) -> bool:
    """True if D/E > 5 and the company is NOT in Financials (where high
    leverage is structurally normal, per Day 13's carve-out)."""
    if de_ratio is None or broad_sector == "Financials":
        return False
    return de_ratio > 5


def interest_coverage(
    operating_profit: float, other_income: Optional[float], interest: Optional[float]
) -> Optional[float]:
    """(operating_profit + other_income) / interest. None if interest == 0
    (debt-free) — see icr_label() for the paired display label."""
    if interest is None or interest == 0:
        return None
    return (operating_profit + (other_income or 0)) / interest


def icr_label(icr: Optional[float], interest: Optional[float]) -> str:
    """Separate display label column, per Day 9: ICR=None because the
    company is debt-free displays as 'Debt Free', not a blank/null."""
    if icr is None:
        if interest is None or interest == 0:
            return "Debt Free"
        return "N/A"
    return f"{icr:.2f}x"


def icr_warning_flag(icr: Optional[float]) -> bool:
    """True if ICR < 1.5 — at risk of not covering interest payments."""
    if icr is None:
        return False
    return icr < 1.5


def net_debt(borrowings: float, investments: Optional[float]) -> float:
    """borrowings - investments (investments as liquid-asset proxy).
    Negative result means net cash positive."""
    return (borrowings or 0) - (investments or 0)


def asset_turnover(sales: float, total_assets: float) -> Optional[float]:
    """sales / total_assets. None if total_assets == 0."""
    if total_assets is None or total_assets == 0:
        return None
    return sales / total_assets
