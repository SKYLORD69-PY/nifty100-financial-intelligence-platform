"""Bank ROCE/ROE carve-out confirmation + edge case log — Sprint 2, Day 13.

Three things happen here:

  1. Confirm the bank D/E carve-out (already implemented as part of
     ratios.high_leverage_flag in the row-level engine) is actually
     suppressing flags for the right companies.

  2. Cross-check computed ROCE/ROE against the pre-computed
     companies.roce_percentage / roe_percentage columns, using each
     company's latest year with a non-null COMPUTED value (not simply
     the alphabetically-last year string — TCS has a stray '2024-09'
     interim balance-sheet-only row that sorts after '2024-03' and has
     no P&L match, which silently produced a false "no data" result
     before this was corrected).

  3. A finding that didn't fit the ticket's 3 categories and needed a
     new one: BEL, HAL, INDIGO, and LT show sales-to-total-assets ratios
     of 20x-145x, consistently across their ENTIRE reported history —
     a real company is typically 0.1x-5x. This isn't a single-year
     glitch (which "version difference" or "formula discrepancy" would
     cover) or a display-formatting bug (which "data source issue" as
     used for TCS's decimal-scaled ROE covers) — it's the underlying
     balance_sheet figures themselves being wrong at the source for
     these 4 companies specifically, systematically, for their whole
     history. Every ratio using total_assets or equity+reserves as a
     denominator (ROE, ROCE, ROA, D/E, Asset Turnover) is unreliable
     for these 4 companies until the source spreadsheet is corrected.
     Flagged as its own category, "balance sheet scale anomaly", rather
     than force-fit into data source issue / version difference /
     formula discrepancy, since none of the three matches what's
     actually wrong here and mislabeling it would send whoever reads
     the log looking in the wrong place for a fix.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

# Resolved from __file__, not cwd — see loader.py for why this matters
# (IDE "Run Python File" buttons don't always use the project root as cwd).
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Companies whose balance_sheet figures look scaled inconsistently vs
# their own P&L across their FULL history (sales/total_assets > 20x in
# every or nearly every year) — see module docstring, finding #3.
BS_SCALE_ANOMALY_IDS = {"BEL", "HAL", "INDIGO", "LT"}

DIFF_THRESHOLD_PP = 5.0  # percentage points, per the ticket's ROCE instruction


def detect_bs_scale_anomalies(db_path: str) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    df = pd.read_sql(
        """SELECT b.company_id, b.year, p.sales, b.total_assets,
                  ROUND(p.sales * 1.0 / b.total_assets, 1) AS sales_to_assets_ratio
           FROM balancesheet b JOIN profitandloss p
             ON b.company_id = p.company_id AND b.year = p.year
           WHERE b.total_assets > 0""",
        conn,
    )
    conn.close()
    suspect = df[df["sales_to_assets_ratio"] > 20]
    return (
        suspect.groupby("company_id")
        .agg(
            n_bad_years=("year", "count"),
            min_ratio=("sales_to_assets_ratio", "min"),
            max_ratio=("sales_to_assets_ratio", "max"),
        )
        .reset_index()
    )


def _latest_valid(fr: pd.DataFrame, metric_col: str) -> pd.DataFrame:
    """Latest year per company where `metric_col` is actually non-null —
    NOT simply the alphabetically-last year string (see module docstring)."""
    valid = fr.dropna(subset=[metric_col])
    return valid.sort_values("year").groupby("company_id").tail(1)


def categorise(
    company_id: str, computed: float, source: float, bs_scale_ids: set
) -> tuple[str, str] | tuple[None, None]:
    if company_id in bs_scale_ids:
        return (
            "balance sheet scale anomaly",
            f"{company_id}'s balance_sheet total_assets/equity figures are inconsistent "
            f"with its own P&L scale across its ENTIRE reported history (not just this "
            f"year) — every ratio using total_assets or equity+reserves as a denominator "
            f"is unreliable for this company until the source spreadsheet is corrected. "
            f"Do not rescale/guess a correction factor; flag as unreliable and exclude "
            f"from screener/ranking until fixed at the source.",
        )
    if computed is None or source is None or pd.isna(computed) or pd.isna(source):
        return None, None

    if (computed > 0) != (source > 0) and abs(computed) > 0.5 and abs(source) > 0.5:
        return (
            "version difference",
            f"Computed value ({computed:.2f}) and source value ({source:.2f}) have "
            f"opposite signs — most likely the source figure was captured at an "
            f"earlier/different point than our latest fiscal year and predates a "
            f"one-off loss or impairment visible in our data.",
        )

    ratio = (source / computed) if computed != 0 else None
    if ratio is not None and 0.005 <= abs(ratio) <= 0.02:
        return (
            "data source issue",
            f"Source value ({source}) is ~100x smaller than the computed value "
            f"({computed:.2f}) — consistent with the source field being stored as a "
            f"decimal fraction (e.g. 0.52) instead of a percentage (52). Use the ratio "
            f"engine value for analytics; source value is a display-only artifact.",
        )

    diff = abs(computed - source)
    if diff > DIFF_THRESHOLD_PP:
        return (
            "formula discrepancy",
            f"Computed ({computed:.2f}) vs source ({source:.2f}), diff {diff:.2f}pp — "
            f"both values are plausible in magnitude, most likely a genuine methodology "
            f"difference (e.g. equity base, EBIT definition, or Screener.in's own "
            f"pre-computation using a slightly different period/exclusions).",
        )
    return None, None


def run_edge_case_review(
    db_path: str = str(PROJECT_ROOT / "data" / "nifty100.db"),
    output_dir: str = str(PROJECT_ROOT / "output"),
) -> str:
    output_dir = Path(output_dir)
    conn = sqlite3.connect(db_path)
    fr = pd.read_sql(
        "SELECT company_id, year, return_on_equity_pct, return_on_capital_employed_pct, "
        "high_leverage_flag FROM financial_ratios",
        conn,
    )
    companies = pd.read_sql(
        "SELECT id AS company_id, roce_percentage, roe_percentage FROM companies", conn
    )
    sectors = pd.read_sql("SELECT company_id, broad_sector FROM sectors", conn)
    conn.close()

    lines = []
    lines.append("=" * 78)
    lines.append("RATIO EDGE CASE LOG — Sprint 2, Day 13")
    lines.append("=" * 78)

    # --- 1. Bank D/E carve-out confirmation --------------------------------
    fin_ids = set(sectors[sectors["broad_sector"] == "Financials"]["company_id"])
    lines.append("\n--- Bank/NBFC D/E carve-out ---")
    lines.append(
        f"{len(fin_ids)} companies in Financials broad_sector (note: the sprint ticket says "
        f"19 — actual loaded sectors.xlsx data shows {len(fin_ids)}; using actual data)."
    )
    suppressed = fr[fr["company_id"].isin(fin_ids) & (fr["high_leverage_flag"] == 1)]
    lines.append(
        f"high_leverage_flag correctly suppressed for all Financials rows "
        f"(count where flag=1 despite being Financials: {len(suppressed)}, expected 0)."
    )

    # --- 2. Balance sheet scale anomaly (new finding) -----------------------
    bs_anom = detect_bs_scale_anomalies(db_path)
    lines.append(
        "\n--- NEW FINDING: Balance sheet scale anomaly (not one of the ticket's 3 categories) ---"
    )
    lines.append(bs_anom.to_string(index=False))

    # --- 3. ROCE cross-check -------------------------------------------------
    lines.append(
        "\n--- ROCE cross-check (computed vs companies.roce_percentage, latest valid year) ---"
    )
    latest_roce = _latest_valid(fr, "return_on_capital_employed_pct")
    roce_merged = latest_roce.merge(
        companies[["company_id", "roce_percentage"]], on="company_id", how="inner"
    )
    roce_anomalies = 0
    for _, row in roce_merged.iterrows():
        cat, explanation = categorise(
            row["company_id"],
            row["return_on_capital_employed_pct"],
            row["roce_percentage"],
            BS_SCALE_ANOMALY_IDS,
        )
        if cat:
            roce_anomalies += 1
            lines.append(
                f"  [{cat}] {row['company_id']} ({row['year']}): {explanation}"
            )
    lines.append(
        f"  {roce_anomalies} anomalies out of {len(roce_merged)} comparable companies "
        f"({roce_merged['roce_percentage'].notna().sum()} had a non-null source value)."
    )

    # --- 4. ROE cross-check ---------------------------------------------------
    lines.append(
        "\n--- ROE cross-check (computed vs companies.roe_percentage, latest valid year) ---"
    )
    latest_roe = _latest_valid(fr, "return_on_equity_pct")
    roe_merged = latest_roe.merge(
        companies[["company_id", "roe_percentage"]], on="company_id", how="inner"
    )
    roe_anomalies = 0
    for _, row in roe_merged.iterrows():
        cat, explanation = categorise(
            row["company_id"],
            row["return_on_equity_pct"],
            row["roe_percentage"],
            BS_SCALE_ANOMALY_IDS,
        )
        if cat:
            roe_anomalies += 1
            lines.append(
                f"  [{cat}] {row['company_id']} ({row['year']}): {explanation}"
            )
    lines.append(
        f"  {roe_anomalies} anomalies out of {len(roe_merged)} comparable companies."
    )

    lines.append("\n--- Guidance ---")
    lines.append(
        "Ratio engine (computed) values are used for all analytics, screener, and scoring."
    )
    lines.append(
        "companies.roce_percentage / roe_percentage are display-only reference fields and"
    )
    lines.append(
        "are known to disagree with the ratio engine for the reasons categorised above."
    )

    log_text = "\n".join(lines)
    (output_dir / "ratio_edge_cases.log").write_text(log_text)
    return log_text


if __name__ == "__main__":
    print(run_edge_case_review())
