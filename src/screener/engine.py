"""Screener engine — Sprint 3, Days 15-17.

Filter engine loads config/screener_config.yaml and applies threshold
filters to the "universe" (analytics.universe.build_universe — latest
valid year per company, ratios + valuation + sector joined).

COMPOSITE SCORE: this sprint's ticket specifies a more detailed formula
(35% Profitability / 30% Cash Quality / 20% Growth / 15% Leverage, 8
named sub-components) than Sprint 2 used for `financial_ratios.
composite_quality_score` (a simpler 30/25/25/20 ROE/FCF/ROCE/DE blend).
The two aren't reconcilable as the same number — this module computes
the Sprint 3 version as `composite_score` (the screener's own ranking
score) rather than overwriting Sprint 2's column, since Sprint 2's
column is still referenced elsewhere (e.g. Sprint 2's own edge case
review). See SPRINT3_SUMMARY.md for the full reasoning; the project
doc's own version history anticipates this ("1.2 Post-Sprint 3 -
Screener and scoring refinements after testing").

BS_SCALE_ANOMALY EXCLUSION: BEL, HAL, INDIGO, LT (flagged in Sprint 2)
are excluded from the cohort used to derive P10/P90 winsorisation
bounds — their absurd raw ratios (ROE > 3000% for two of them) would
badly distort the bounds for every other company. Their own
composite_score is set to None rather than computed from those bounds,
since we don't actually know their true financial position.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from analytics import cagr as cagr_mod, scoring  # noqa: E402
from analytics.edge_case_review import BS_SCALE_ANOMALY_IDS  # noqa: E402

CONFIG_PATH = PROJECT_ROOT / "config" / "screener_config.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    return yaml.safe_load(path.read_text())


# ---------------------------------------------------------------------------
# FCF CAGR — needed for composite score, wasn't computed in Sprint 2
# ---------------------------------------------------------------------------
def compute_fcf_cagr_5yr(db_path: str) -> pd.DataFrame:
    import sqlite3

    conn = sqlite3.connect(db_path)
    fr = pd.read_sql(
        "SELECT company_id, year, free_cash_flow_cr FROM financial_ratios", conn
    )
    conn.close()

    fcf_series: dict[str, dict[str, float]] = {}
    for _, row in fr.dropna(subset=["free_cash_flow_cr"]).iterrows():
        fcf_series.setdefault(row["company_id"], {})[row["year"]] = row[
            "free_cash_flow_cr"
        ]

    records = []
    for _, row in fr.iterrows():
        cid, yr = row["company_id"], row["year"]
        result = cagr_mod.cagr_for_window(fcf_series.get(cid, {}), yr, 5)
        records.append(
            {
                "company_id": cid,
                "year": yr,
                "fcf_cagr_5yr": result.value,
                "fcf_cagr_5yr_flag": result.flag,
            }
        )
    return pd.DataFrame(records)


def persist_fcf_cagr(db_path: str, fcf_cagr_df: pd.DataFrame) -> None:
    """Adds fcf_cagr_5yr/_flag columns to financial_ratios if not already
    present, and populates them — a Sprint 3 addition to the Sprint 2 table."""
    import sqlite3

    conn = sqlite3.connect(db_path)
    existing_cols = {
        r[1] for r in conn.execute("PRAGMA table_info(financial_ratios)").fetchall()
    }
    if "fcf_cagr_5yr" not in existing_cols:
        conn.execute("ALTER TABLE financial_ratios ADD COLUMN fcf_cagr_5yr NUMERIC")
        conn.execute("ALTER TABLE financial_ratios ADD COLUMN fcf_cagr_5yr_flag TEXT")
    conn.executemany(
        "UPDATE financial_ratios SET fcf_cagr_5yr = ?, fcf_cagr_5yr_flag = ? WHERE company_id = ? AND year = ?",
        [
            (r.fcf_cagr_5yr, r.fcf_cagr_5yr_flag, r.company_id, r.year)
            for r in fcf_cagr_df.itertuples()
        ],
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Composite score (Day 17)
# ---------------------------------------------------------------------------
def _score_against_cohort(
    target: pd.DataFrame, cohort: pd.DataFrame, col: str, higher_is_better: bool = True
) -> pd.Series:
    """Winsorised 0-100 score for `target[col]`, with P10/P90 bounds derived
    from `cohort` (which may be a smaller/filtered subset of target — e.g.
    BS-scale-anomaly companies excluded, or a single sector's peers)."""
    valid = cohort[col].dropna()
    if len(valid) < scoring.MIN_COHORT_SIZE:
        return pd.Series(np.nan, index=target.index)
    p10, p90 = valid.quantile(0.10), valid.quantile(0.90)
    if p90 == p10:
        return pd.Series(
            [50.0 if pd.notna(v) else np.nan for v in target[col]], index=target.index
        )
    clipped = target[col].clip(lower=p10, upper=p90)
    scaled = (clipped - p10) / (p90 - p10) * 100
    return scaled if higher_is_better else (100 - scaled)


def _substitute_debt_free_icr(
    df: pd.DataFrame, cohort: pd.DataFrame
) -> tuple[pd.Series, pd.Series]:
    """'Debt Free' (icr=None, icr_label='Debt Free') is the best possible
    leverage position, not a missing value. Substitutes the cohort's P90
    interest coverage (among companies that actually carry debt) for
    debt-free companies before winsorising, so they score at the top of
    the band instead of falling out of the average as NaN. Returns
    (target_values, cohort_values) both with the substitution applied.
    """
    cohort_with_debt = cohort.loc[
        cohort["icr_label"] != "Debt Free", "interest_coverage"
    ].dropna()
    substitute = (
        cohort_with_debt.quantile(0.90) if len(cohort_with_debt) > 0 else np.nan
    )
    target_icr = df["interest_coverage"].where(
        df["icr_label"] != "Debt Free", substitute
    )
    cohort_icr = cohort["interest_coverage"].where(
        cohort["icr_label"] != "Debt Free", substitute
    )
    return target_icr, cohort_icr


MIN_WEIGHT_COVERAGE = (
    0.60  # require at least 60% of total weight present to compute a score
)


def _composite_from_cohort(
    target: pd.DataFrame, cohort: pd.DataFrame, config: dict
) -> pd.Series:
    """The full 8-component composite score for every row in `target`,
    with winsorisation bounds derived from `cohort`. Used for both the
    universe-wide score (cohort = all non-anomalous companies) and the
    sector-relative score (cohort = that sector's non-anomalous companies).

    REWEIGHTS PROPORTIONALLY across whatever components are actually
    available per row, rather than requiring all 8 non-null. A strict
    "all 8 or nothing" version only scored 44/91 companies in testing —
    fcf_cagr_5yr alone is null for about half the universe, since FCF
    frequently flips sign year to year and the CAGR engine correctly
    returns None (TURNAROUND/BOTH_NEGATIVE/etc, see cagr.py) rather than
    a fabricated number. Silently dropping half the universe from a
    "sorted by composite score" ranking isn't useful; proportional
    reweighting is the standard fix for composite indices with partial
    coverage — it preserves the ticket's relative weights among whatever
    is available rather than changing them. A row needs at least 60% of
    the total weight present or it's still None — this isn't "always
    compute something from any two components".
    """
    cfg = config["composite_score"]
    icr_target, icr_cohort = _substitute_debt_free_icr(target, cohort)
    icr_target_df = target.assign(_icr_sub=icr_target)
    icr_cohort_df = cohort.assign(_icr_sub=icr_cohort)

    components = {
        "roe": (
            cfg["profitability"]["components"]["roe"],
            _score_against_cohort(target, cohort, "return_on_equity_pct"),
        ),
        "roce": (
            cfg["profitability"]["components"]["roce"],
            _score_against_cohort(target, cohort, "return_on_capital_employed_pct"),
        ),
        "npm": (
            cfg["profitability"]["components"]["npm"],
            _score_against_cohort(target, cohort, "net_profit_margin_pct"),
        ),
        "fcf_cagr": (
            cfg["cash_quality"]["components"]["fcf_cagr_5yr"],
            _score_against_cohort(target, cohort, "fcf_cagr_5yr"),
        ),
        "cfo_pat": (
            cfg["cash_quality"]["components"]["cfo_pat_ratio"],
            _score_against_cohort(target, cohort, "cfo_quality_score"),
        ),
        "fcf_pos": (
            cfg["cash_quality"]["components"]["fcf_positive_flag"],
            (target["free_cash_flow_cr"] > 0)
            .map({True: 100.0, False: 0.0})
            .where(target["free_cash_flow_cr"].notna()),
        ),
        "rev_cagr": (
            cfg["growth"]["components"]["revenue_cagr_5yr"],
            _score_against_cohort(target, cohort, "revenue_cagr_5yr"),
        ),
        "pat_cagr": (
            cfg["growth"]["components"]["pat_cagr_5yr"],
            _score_against_cohort(target, cohort, "pat_cagr_5yr"),
        ),
        "de": (
            cfg["leverage"]["components"]["de_score"],
            _score_against_cohort(
                target, cohort, "debt_to_equity", higher_is_better=False
            ),
        ),
        "icr": (
            cfg["leverage"]["components"]["icr_score"],
            _score_against_cohort(icr_target_df, icr_cohort_df, "_icr_sub"),
        ),
    }

    scores_df = pd.DataFrame(
        {name: s for name, (_, s) in components.items()}, index=target.index
    )
    weights = pd.Series({name: w for name, (w, _) in components.items()})

    available_mask = scores_df.notna()
    weighted_sum = (scores_df.fillna(0) * weights).sum(axis=1)
    weight_covered = available_mask.mul(weights, axis=1).sum(axis=1)

    composite = weighted_sum / weight_covered
    composite[weight_covered < MIN_WEIGHT_COVERAGE] = np.nan
    composite[target["company_id"].isin(BS_SCALE_ANOMALY_IDS)] = np.nan
    return composite


def compute_composite_score(universe: pd.DataFrame, config: dict) -> pd.DataFrame:
    df = universe.copy()
    clean = df[~df["company_id"].isin(BS_SCALE_ANOMALY_IDS)]

    df["composite_score"] = _composite_from_cohort(df, clean, config)

    sector_relative = pd.Series(np.nan, index=df.index)
    for sector_name, grp in df.groupby("broad_sector"):
        clean_grp = grp[~grp["company_id"].isin(BS_SCALE_ANOMALY_IDS)]
        if len(clean_grp) < scoring.MIN_COHORT_SIZE:
            continue  # too few peers in this sector for a meaningful percentile band
        sector_relative.loc[grp.index] = _composite_from_cohort(grp, clean_grp, config)
    df["sector_relative_composite_score"] = sector_relative

    return df


# ---------------------------------------------------------------------------
# Generic filter engine (Day 15)
# ---------------------------------------------------------------------------
def apply_filters(
    scored_universe: pd.DataFrame, filter_values: dict, config: dict
) -> pd.DataFrame:
    """filter_values: {filter_key: threshold}, keys matching config['filters'].

    Handles the two special cases from Day 15:
      - de_max: Financials-sector companies skip the D/E filter entirely
        (structurally high leverage is normal for banks/NBFCs/insurers)
      - icr_min: a 'Debt Free' company always passes any ICR minimum,
        since Debt Free represents infinite interest coverage
      - de_max == 0 specifically means "exactly debt-free" (== 0), not
        "<= 0" — needed for the Debt-Free Blue Chip preset
    """
    df = scored_universe.copy()
    df = df[
        ~df["company_id"].isin(BS_SCALE_ANOMALY_IDS)
    ]  # unreliable raw ratios, see Sprint 2 finding
    mask = pd.Series(True, index=df.index)
    filters_cfg = config["filters"]

    for key, threshold in filter_values.items():
        if key not in filters_cfg:
            continue  # e.g. special-case keys like 'fcf_positive_latest' handled by preset functions directly
        spec = filters_cfg[key]
        col, direction = spec["column"], spec["direction"]

        if key == "de_max" and threshold <= 0.1:
            # negligible-debt check (Debt-Free Blue Chip) — the Financials
            # carveout below must NOT apply here regardless of the exact
            # threshold. Its purpose is "don't penalise structurally-normal
            # bank leverage against a >0 ceiling"; applying it to a
            # near-zero check would let any bank through regardless of its
            # real D/E (confirmed in testing: with threshold==0, 16/18
            # Debt-Free Blue Chip results were Financials companies with
            # D/E up to 14.87, not debt-free at all). Skip straight to the
            # mask, bypassing the carveout below.
            mask &= (df[col] <= threshold).fillna(False)
            continue

        if direction == "min":
            row_mask = df[col] >= threshold
        else:
            row_mask = df[col] <= threshold

        if spec.get("financials_carveout"):
            row_mask = row_mask | (df["broad_sector"] == "Financials")
        if spec.get("debt_free_is_infinity") and direction == "min":
            row_mask = row_mask | (df["icr_label"] == "Debt Free")

        mask &= row_mask.fillna(False)

    return df[mask].copy()


# ---------------------------------------------------------------------------
# 6 preset screeners (Day 16)
# ---------------------------------------------------------------------------
def run_preset(
    preset_key: str, scored_universe: pd.DataFrame, config: dict
) -> pd.DataFrame:
    preset = config["presets"][preset_key]

    if preset_key == "turnaround_watch":
        # special case: needs YoY D/E trend, not a single-snapshot threshold
        df = scored_universe.copy()
        base_filters = {
            k: v for k, v in preset["filters"].items() if k in config["filters"]
        }
        result = apply_filters(df, base_filters, config)
        result = result[result["free_cash_flow_cr"] > 0]  # fcf_positive_latest
        result = result[
            result["prior_de"].notna() & (result["debt_to_equity"] < result["prior_de"])
        ]  # de_declining_yoy
        return result.sort_values("composite_score", ascending=False)

    result = apply_filters(scored_universe, preset["filters"], config)
    return result.sort_values("composite_score", ascending=False)


def run_all_presets(
    scored_universe: pd.DataFrame, config: dict
) -> dict[str, pd.DataFrame]:
    return {key: run_preset(key, scored_universe, config) for key in config["presets"]}
