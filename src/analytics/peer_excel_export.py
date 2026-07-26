"""peer_comparison.xlsx exporter — Sprint 3, Day 20.

11 sheets (one per peer group): company_id, company_name, then Value +
Percentile columns for each of the 10 PEER_METRICS (20 metric columns
total). Percentile cells colour-coded green/yellow/red. Benchmark
company row gets a gold background. Summary row at the bottom uses a
real Excel =MEDIAN() formula per metric, not a hardcoded snapshot —
run recalc.py after writing so cached values are populated (openpyxl
doesn't evaluate formulas itself; readers relying on cached values,
including Claude re-reading this file later, would see None otherwise).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from analytics.peer import PEER_METRICS  # noqa: E402

GREEN = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
YELLOW = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
RED = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
GOLD = PatternFill(start_color="FFD966", end_color="FFD966", fill_type="solid")
HEADER_FILL = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
HEADER_FONT = Font(name="Arial", color="FFFFFF", bold=True, size=10)
BODY_FONT = Font(name="Arial", size=10)
BOLD_FONT = Font(name="Arial", size=10, bold=True)
THIN = Side(style="thin", color="D1D5DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _percentile_fill(p) -> PatternFill | None:
    if p is None or pd.isna(p):
        return None
    if p >= 0.75:
        return GREEN
    if p <= 0.25:
        return RED
    return YELLOW


def build_wide_table(
    peer_pct: pd.DataFrame, group_name: str, companies: pd.DataFrame, benchmarks: set
) -> pd.DataFrame:
    grp = peer_pct[peer_pct["peer_group_name"] == group_name]
    wide = grp.pivot_table(
        index="company_id",
        columns="metric",
        values=["value", "percentile_rank"],
        aggfunc="first",
    )
    wide.columns = [f"{metric}__{kind}" for kind, metric in wide.columns]
    wide = wide.reset_index()
    wide = wide.merge(companies, left_on="company_id", right_on="id", how="left").drop(
        columns=["id"]
    )
    wide["is_benchmark"] = wide["company_id"].isin(benchmarks)
    return wide


def _write_sheet(wb: Workbook, group_name: str, wide: pd.DataFrame) -> None:
    ws = wb.create_sheet(group_name[:31])
    metric_labels = list(PEER_METRICS.keys())
    headers = (
        ["Ticker", "Company"]
        + [f"{m} (Value)" for m in metric_labels]
        + [f"{m} (Pctile)" for m in metric_labels]
    )

    for j, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=j, value=h)
        cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, BORDER
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    n = len(wide)
    for i, (_, row) in enumerate(wide.iterrows(), start=2):
        is_bench = bool(row["is_benchmark"])
        row_fill = GOLD if is_bench else None

        vals = [row["company_id"], row["company_name"]]
        for m in metric_labels:
            v = row.get(f"{m}__value")
            vals.append(None if pd.isna(v) else round(float(v), 2))
        for m in metric_labels:
            p = row.get(f"{m}__percentile_rank")
            vals.append(None if pd.isna(p) else round(float(p), 3))

        for j, v in enumerate(vals, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BOLD_FONT if is_bench else BODY_FONT
            cell.border = BORDER
            if row_fill:
                cell.fill = row_fill
            if j > 2 + len(metric_labels):  # percentile columns
                pctile_val = vals[j - 1]
                fill = _percentile_fill(pctile_val)
                if fill and not is_bench:
                    cell.fill = fill
                if pctile_val is not None:
                    cell.number_format = "0.0%"

    # summary row: peer group MEDIAN per metric, real formula (not hardcoded)
    summary_row = n + 2
    ws.cell(row=summary_row, column=1, value="Peer Group Median").font = BOLD_FONT
    for k, m in enumerate(metric_labels):
        col_idx = 3 + k  # value columns start at col 3
        col_letter = get_column_letter(col_idx)
        formula = f"=MEDIAN({col_letter}2:{col_letter}{n + 1})"
        cell = ws.cell(row=summary_row, column=col_idx, value=formula)
        cell.font = BOLD_FONT
        cell.number_format = "0.00"

    for j in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(j)].width = 14
    ws.column_dimensions["B"].width = 28
    ws.freeze_panes = "C2"


def export_peer_comparison(db_path: str, output_path: str) -> None:
    conn = sqlite3.connect(db_path)
    peer_pct = pd.read_sql("SELECT * FROM peer_percentiles", conn)
    peer_groups = pd.read_sql(
        "SELECT peer_group_name, company_id, is_benchmark FROM peer_groups", conn
    )
    companies = pd.read_sql("SELECT id, company_name FROM companies", conn)
    conn.close()

    wb = Workbook()
    wb.remove(wb.active)
    for group_name in sorted(peer_pct["peer_group_name"].unique()):
        benchmarks = set(
            peer_groups[
                (peer_groups.peer_group_name == group_name)
                & (peer_groups.is_benchmark == 1)
            ]["company_id"]
        )
        wide = build_wide_table(peer_pct, group_name, companies, benchmarks)
        _write_sheet(wb, group_name, wide)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)


if __name__ == "__main__":
    db_path = str(PROJECT_ROOT / "data" / "nifty100.db")
    export_peer_comparison(
        db_path, str(PROJECT_ROOT / "output" / "peer_comparison.xlsx")
    )
    print("Written output/peer_comparison.xlsx")
