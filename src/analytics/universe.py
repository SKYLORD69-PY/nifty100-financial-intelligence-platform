"""Shared 'current snapshot' universe builder — Sprint 3.

Both the screener (Day 15-17) and peer engine (Day 18) need the same
thing: one row per company representing its most recent, well-formed
financial snapshot, with ratios + valuation multiples + sector all
joined together. Built once here so both modules stay consistent
rather than each re-deriving "latest year" slightly differently.

LATEST-YEAR SELECTION: uses the latest year where return_on_equity_pct
is non-null as the anchor, not simply the alphabetically-last year
string. Sprint 2 found a real bug from the naive approach — TCS has a
stray '2024-09' interim balance-sheet-only row that sorts after
'2024-03' alphabetically but has no matching P&L data, which silently
produced nulls for a company that actually had a perfectly good latest
year available. Anchoring on a core P&L-derived ratio being non-null
avoids that class of mistake.

MARKET_CAP YEAR ALIGNMENT: financial_ratios uses fiscal-year strings
('2024-03'); market_cap uses plain calendar years (2024). Aligned by
matching the fiscal year's YYYY prefix to market_cap's integer year —
the two are populated on the same year numbering in this dataset, so
this is a same-year join, not an approximation across a boundary.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def build_universe(
    db_path: str = str(PROJECT_ROOT / "data" / "nifty100.db"),
) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    fr = pd.read_sql("SELECT * FROM financial_ratios", conn)
    pl = pd.read_sql(
        "SELECT company_id, year, sales, net_profit FROM profitandloss", conn
    )
    mc = pd.read_sql(
        "SELECT company_id, year, market_cap_crore, pe_ratio, pb_ratio, "
        "ev_ebitda, dividend_yield_pct FROM market_cap",
        conn,
    )
    sectors = pd.read_sql(
        "SELECT company_id, broad_sector, sub_sector FROM sectors", conn
    )
    companies = pd.read_sql(
        "SELECT id AS company_id, company_name FROM companies", conn
    )
    conn.close()

    latest = (
        fr.dropna(subset=["return_on_equity_pct"])
        .sort_values("year")
        .groupby("company_id")
        .tail(1)
    )

    # prior-year D/E for each company (Turnaround Watch preset needs YoY trend,
    # not just a snapshot) — computed here once so every consumer gets it for free.
    fr_sorted = fr.sort_values(["company_id", "year"])
    fr_sorted["prior_de"] = fr_sorted.groupby("company_id")["debt_to_equity"].shift(1)
    prior_de_at_latest = fr_sorted.merge(
        latest[["company_id", "year"]], on=["company_id", "year"], how="inner"
    )[["company_id", "prior_de"]]
    latest = latest.merge(prior_de_at_latest, on="company_id", how="left")

    latest = latest.merge(pl, on=["company_id", "year"], how="left")

    latest["_calendar_year"] = latest["year"].str.slice(0, 4).astype(int)
    latest = latest.merge(
        mc,
        left_on=["company_id", "_calendar_year"],
        right_on=["company_id", "year"],
        how="left",
        suffixes=("", "_mc"),
    )
    latest = latest.drop(columns=["year_mc"], errors="ignore")

    latest = latest.merge(sectors, on="company_id", how="left")
    latest = latest.merge(companies, on="company_id", how="left")

    return latest.reset_index(drop=True)
