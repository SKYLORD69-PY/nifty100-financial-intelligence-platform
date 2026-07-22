"""Cash flow KPIs and capital allocation classifier — Sprint 2, Day 11."""

from __future__ import annotations

from typing import NamedTuple, Optional


def free_cash_flow(operating_activity: float, investing_activity: float) -> float:
    """CFO + CFI. Negative values are expected and allowed."""
    return (operating_activity or 0) + (investing_activity or 0)


class CfoQuality(NamedTuple):
    score: Optional[float]  # averaged CFO/PAT ratio
    label: str


def cfo_quality_score(cfo_pat_pairs: list[tuple[float, float]]) -> CfoQuality:
    """CFO/PAT ratio averaged over up to the trailing 5 years supplied.

    `cfo_pat_pairs` is [(cfo_year1, pat_year1), ...] for whatever years
    are available (engine passes up to 5, fewer if the company is younger).
    Years where PAT == 0 are excluded from the average (undefined ratio for
    that year) rather than poisoning the whole average.
    """
    valid_ratios = [
        cfo / pat
        for cfo, pat in cfo_pat_pairs
        if pat not in (0, None) and cfo is not None
    ]
    if not valid_ratios:
        return CfoQuality(None, "Insufficient Data")
    avg = sum(valid_ratios) / len(valid_ratios)
    if avg > 1.0:
        label = "High Quality"
    elif avg >= 0.5:
        label = "Moderate"
    else:
        label = "Accrual Risk"
    return CfoQuality(avg, label)


class CapexIntensity(NamedTuple):
    pct: Optional[float]
    label: Optional[str]


def capex_intensity(investing_activity: float, sales: float) -> CapexIntensity:
    """abs(CFI) / sales * 100. None if sales == 0."""
    if sales is None or sales == 0:
        return CapexIntensity(None, None)
    pct = abs(investing_activity) / sales * 100
    if pct < 3:
        label = "Asset Light"
    elif pct <= 8:
        label = "Moderate"
    else:
        label = "Capital Intensive"
    return CapexIntensity(pct, label)


def fcf_conversion_rate(fcf: float, operating_profit: float) -> Optional[float]:
    """FCF / operating_profit * 100. None if operating_profit == 0."""
    if operating_profit is None or operating_profit == 0:
        return None
    return (fcf / operating_profit) * 100


# ---------------------------------------------------------------------------
# Capital allocation 8-pattern classifier
# ---------------------------------------------------------------------------
# The ticket defines 7 of the 8 possible +/- sign combinations for
# (CFO, CFI, CFF), with (+,-,-) further split into two labels by whether
# CFO/PAT is "high". It doesn't say what "high" means numerically, so this
# reuses the CFO Quality Score's own >1.0 cutoff for consistency, since
# that's the only "high CFO/PAT" threshold defined anywhere in the spec.
#
# The remaining 8th combination, (-,+,-)  [CFO<0, CFI>0, CFF<0: losing
# money operationally, selling off assets/investments, AND paying down
# debt or dividends from the proceeds] isn't named in the ticket. Labelled
# "Deleveraging via Asset Sales" here as a reasonable, distinct fill-in —
# flagging this as a gap filled rather than a literal spec requirement.
PATTERN_LABELS = {
    (
        "+",
        "-",
        "-",
    ): "Reinvestor",  # default; overridden to Shareholder Returns below when CFO/PAT is high
    ("+", "+", "-"): "Liquidating Assets",
    ("-", "+", "+"): "Distress Signal",
    ("-", "-", "+"): "Growth Funded by Debt",
    ("+", "+", "+"): "Cash Accumulator",
    ("-", "-", "-"): "Pre-Revenue",
    ("+", "-", "+"): "Mixed",
    ("-", "+", "-"): "Deleveraging via Asset Sales",  # gap-fill, see note above
}


def _sign(x: Optional[float]) -> str:
    if x is None:
        return "0"
    try:
        if (
            isinstance(x, float) and x != x
        ):  # NaN != NaN is the classic, dependency-free NaN test
            return "0"
    except TypeError:
        pass
    return "+" if x >= 0 else "-"


class CapitalAllocation(NamedTuple):
    cfo_sign: str
    cfi_sign: str
    cff_sign: str
    pattern_label: str


def classify_capital_allocation(
    cfo: Optional[float],
    cfi: Optional[float],
    cff: Optional[float],
    cfo_pat_ratio: Optional[float] = None,
) -> CapitalAllocation:
    signs = (_sign(cfo), _sign(cfi), _sign(cff))
    label = PATTERN_LABELS.get(signs, "Uncategorised")
    if signs == ("+", "-", "-") and cfo_pat_ratio is not None and cfo_pat_ratio > 1.0:
        label = "Shareholder Returns"
    return CapitalAllocation(signs[0], signs[1], signs[2], label)
