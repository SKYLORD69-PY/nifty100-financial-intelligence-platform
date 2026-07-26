"""Shared cross-sectional winsorised scoring — used by Sprint 2's
composite_quality_score and Sprint 3's screener composite score.

Moved out of engine.py (Sprint 2) into its own module rather than
duplicating it in the screener, so both sprints' scoring logic can
never quietly drift apart.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_COHORT_SIZE = (
    5  # minimum non-null observations for a percentile band to be meaningful
)


def winsorised_score(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """Cap each value at the cohort's P10/P90, then scale linearly to 0-100.

    Returns NaN for the whole series if fewer than MIN_COHORT_SIZE non-null
    observations are present — percentile bands aren't meaningful below that.
    """
    valid = series.dropna()
    if len(valid) < MIN_COHORT_SIZE:
        return pd.Series([np.nan] * len(series), index=series.index)
    p10, p90 = valid.quantile(0.10), valid.quantile(0.90)
    if p90 == p10:
        return pd.Series(
            [50.0 if pd.notna(v) else np.nan for v in series], index=series.index
        )
    clipped = series.clip(lower=p10, upper=p90)
    scaled = (clipped - p10) / (p90 - p10) * 100
    return scaled if higher_is_better else (100 - scaled)
