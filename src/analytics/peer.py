"""Peer percentile ranking engine — Sprint 3, Day 18.

Computes PERCENT_RANK (matching SQL's PERCENT_RANK() OVER (PARTITION BY
peer_group ORDER BY metric): (rank-1)/(n-1), RANK() tie semantics) for
10 metrics within each of 11 peer groups, and writes the result to a
new `peer_percentiles` SQLite table.

KNOWN GAP: SBIN is the designated benchmark (is_benchmark=1) for the
"Public Sector Banks" peer group, but SBIN has zero rows in the raw
balance_sheet source data (see SPRINT2_SUMMARY.md) and is therefore
absent from analytics.universe.build_universe() entirely. The left
join below means SBIN still appears as a row in peer_percentiles, with
null value/percentile_rank rather than vanishing silently — an analyst
querying this peer group sees SBIN is a member and can see exactly why
it has no rank, instead of wondering where it went. The other 3
members (BANKBARODA, CANBK, PNB) get percentiles computed correctly
among themselves. This isn't a bug to fix here; the fix is getting
SBIN's balance sheet data into the source spreadsheet.

Every company in this dataset is a member of at most one peer group
(verified empirically — 0 companies with multiple memberships, despite
the schema supporting M:N), so "for companies not in any peer group"
below just means "not present in peer_groups at all", not multi-group
handling.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from analytics.universe import build_universe  # noqa: E402

# metric_key -> (universe column, invert direction so lower=better ranks higher)
PEER_METRICS = {
    "ROE": ("return_on_equity_pct", False),
    "ROCE": ("return_on_capital_employed_pct", False),
    "Net Profit Margin": ("net_profit_margin_pct", False),
    "D/E": ("debt_to_equity", True),  # inverted: lower D/E -> higher percentile
    "FCF": ("free_cash_flow_cr", False),
    "PAT CAGR 5yr": ("pat_cagr_5yr", False),
    "Revenue CAGR 5yr": ("revenue_cagr_5yr", False),
    "EPS CAGR 5yr": ("eps_cagr_5yr", False),
    "Interest Coverage": ("interest_coverage", False),
    "Asset Turnover": ("asset_turnover", False),
}


def percent_rank(series: pd.Series, invert: bool = False) -> pd.Series:
    """SQL PERCENT_RANK() OVER (ORDER BY value): (RANK()-1)/(n-1).
    n counts non-null values only; null values get a null percentile."""
    valid = series.dropna()
    n = len(valid)
    if n <= 1:
        return pd.Series(
            [0.5 if pd.notna(v) else None for v in series], index=series.index
        )
    ranks = series.rank(method="min", ascending=not invert)
    return (ranks - 1) / (n - 1)


def compute_peer_percentiles(
    db_path: str = str(PROJECT_ROOT / "data" / "nifty100.db"),
) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    peer_groups = pd.read_sql(
        "SELECT peer_group_name, company_id, is_benchmark FROM peer_groups", conn
    )
    conn.close()

    universe = build_universe(db_path)
    merged = peer_groups.merge(
        universe, on="company_id", how="left"
    )  # left join -> keep SBIN visible even though ratios are all null

    records = []
    for group_name, grp in merged.groupby("peer_group_name"):
        for metric_label, (col, invert) in PEER_METRICS.items():
            pct = percent_rank(grp[col], invert=invert)
            for (_, row), p in zip(grp.iterrows(), pct):
                records.append(
                    {
                        "company_id": row["company_id"],
                        "peer_group_name": group_name,
                        "metric": metric_label,
                        "value": None if pd.isna(row[col]) else row[col],
                        "percentile_rank": None if pd.isna(p) else p,
                        "year": row.get("year"),
                    }
                )
    return pd.DataFrame(records)


def unassigned_companies(
    db_path: str = str(PROJECT_ROOT / "data" / "nifty100.db"),
) -> list[str]:
    """Companies with no peer group at all — 'No peer group assigned',
    not an error, per Day 18."""
    conn = sqlite3.connect(db_path)
    all_ids = set(r[0] for r in conn.execute("SELECT id FROM companies").fetchall())
    grouped_ids = set(
        r[0]
        for r in conn.execute("SELECT DISTINCT company_id FROM peer_groups").fetchall()
    )
    conn.close()
    return sorted(all_ids - grouped_ids)


def write_peer_percentiles_table(db_path: str, df: pd.DataFrame) -> None:
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS peer_percentiles (
            company_id TEXT NOT NULL,
            peer_group_name TEXT NOT NULL,
            metric TEXT NOT NULL,
            value NUMERIC,
            percentile_rank NUMERIC,
            year TEXT,
            PRIMARY KEY (company_id, peer_group_name, metric)
        )
    """)
    conn.execute("DELETE FROM peer_percentiles")
    df.to_sql("peer_percentiles", conn, if_exists="append", index=False)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    db_path = str(PROJECT_ROOT / "data" / "nifty100.db")
    df = compute_peer_percentiles(db_path)
    write_peer_percentiles_table(db_path, df)
    print(f"peer_percentiles: {len(df)} rows written")
    print(f"Peer groups covered: {df['peer_group_name'].nunique()} (expect 11)")
    unassigned = unassigned_companies(db_path)
    print(f"Companies with no peer group assigned ({len(unassigned)}): {unassigned}")
