"""screener_output.xlsx exporter — Sprint 3, Day 17.

One sheet per preset. Green fill on cells that meet that preset's own
threshold, red fill on cells that fail it — only for the columns the
preset actually filters on (a preset with no ROE filter doesn't paint
the ROE column at all, since there's no threshold to judge it against).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

GREEN = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
RED = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
HEADER_FILL = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
HEADER_FONT = Font(name="Arial", color="FFFFFF", bold=True, size=10)
BODY_FONT = Font(name="Arial", size=10)
THIN = Side(style="thin", color="D1D5DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

# display_key -> (dataframe column, header label, number format)
DISPLAY_COLUMNS = [
    ("company_id", "Ticker", None),
    ("company_name", "Company", None),
    ("broad_sector", "Sector", None),
    ("return_on_equity_pct", "ROE (%)", '0.00"%"'),
    ("return_on_capital_employed_pct", "ROCE (%)", '0.00"%"'),
    ("net_profit_margin_pct", "NPM (%)", '0.00"%"'),
    ("operating_profit_margin_pct", "OPM (%)", '0.00"%"'),
    ("debt_to_equity", "D/E", '0.00"x"'),
    ("interest_coverage", "ICR", '0.00"x"'),
    ("icr_label", "ICR Label", None),
    ("asset_turnover", "Asset Turnover", '0.00"x"'),
    ("free_cash_flow_cr", "FCF (Rs Cr)", "#,##0"),
    ("revenue_cagr_5yr", "Revenue CAGR 5yr (%)", '0.00"%"'),
    ("revenue_cagr_3yr", "Revenue CAGR 3yr (%)", '0.00"%"'),
    ("pat_cagr_5yr", "PAT CAGR 5yr (%)", '0.00"%"'),
    ("eps_cagr_5yr", "EPS CAGR 5yr (%)", '0.00"%"'),
    ("pe_ratio", "P/E", '0.00"x"'),
    ("pb_ratio", "P/B", '0.00"x"'),
    ("dividend_yield_pct", "Dividend Yield (%)", '0.00"%"'),
    ("dividend_payout_ratio_pct", "Dividend Payout (%)", '0.00"%"'),
    ("market_cap_crore", "Market Cap (Rs Cr)", "#,##0"),
    ("sales", "Sales (Rs Cr)", "#,##0"),
    ("net_profit", "Net Profit (Rs Cr)", "#,##0"),
    ("composite_score", "Composite Score", "0.0"),
]

# preset filter key -> which DISPLAY_COLUMNS column it judges, for the green/red paint
FILTER_TO_DISPLAY_COL = {
    "roe_min": "return_on_equity_pct",
    "de_max": "debt_to_equity",
    "fcf_min": "free_cash_flow_cr",
    "revenue_cagr_5yr_min": "revenue_cagr_5yr",
    "revenue_cagr_3yr_min": "revenue_cagr_3yr",
    "pat_cagr_5yr_min": "pat_cagr_5yr",
    "opm_min": "operating_profit_margin_pct",
    "pe_max": "pe_ratio",
    "pb_max": "pb_ratio",
    "dividend_yield_min": "dividend_yield_pct",
    "dividend_payout_max": "dividend_payout_ratio_pct",
    "icr_min": "interest_coverage",
    "market_cap_min": "market_cap_crore",
    "net_profit_min": "net_profit",
    "eps_cagr_5yr_min": "eps_cagr_5yr",
    "asset_turnover_min": "asset_turnover",
    "sales_min": "sales",
}


def _passes_threshold(
    value,
    direction: str,
    threshold: float,
    is_financials: bool,
    financials_carveout: bool,
    icr_label: str = None,
    debt_free_is_infinity: bool = False,
) -> bool | None:
    if pd.isna(value):
        return None
    if financials_carveout and is_financials:
        return True
    if debt_free_is_infinity and icr_label == "Debt Free":
        return True
    if direction == "min":
        return value >= threshold
    return value <= threshold


def _write_sheet(
    wb: Workbook, sheet_name: str, df: pd.DataFrame, preset_filters: dict, config: dict
) -> None:
    ws = wb.create_sheet(sheet_name[:31])
    cols = [c for c in DISPLAY_COLUMNS if c[0] in df.columns]

    for j, (_, label, _) in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=j, value=label)
        cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, BORDER
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    filters_cfg = config["filters"]
    for i, (_, row) in enumerate(df.iterrows(), start=2):
        for j, (col_key, _, numfmt) in enumerate(cols, start=1):
            value = row[col_key]
            cell = ws.cell(row=i, column=j, value=(None if pd.isna(value) else value))
            cell.font, cell.border = BODY_FONT, BORDER
            if numfmt:
                cell.number_format = numfmt

            for filter_key, threshold in preset_filters.items():
                if (
                    filter_key not in filters_cfg
                    or FILTER_TO_DISPLAY_COL.get(filter_key) != col_key
                ):
                    continue
                spec = filters_cfg[filter_key]
                direction = (
                    "max"
                    if (filter_key == "de_max" and threshold <= 0.1)
                    else spec["direction"]
                )
                passed = _passes_threshold(
                    value,
                    direction,
                    threshold,
                    is_financials=(row.get("broad_sector") == "Financials"),
                    financials_carveout=spec.get("financials_carveout", False)
                    and not (filter_key == "de_max" and threshold <= 0.1),
                    icr_label=row.get("icr_label"),
                    debt_free_is_infinity=spec.get("debt_free_is_infinity", False),
                )
                if passed is True:
                    cell.fill = GREEN
                elif passed is False:
                    cell.fill = RED

    for j, (_, label, _) in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(j)].width = max(12, len(label) + 2)
    ws.freeze_panes = "A2"


def export_screener_output(
    results: dict[str, pd.DataFrame], config: dict, output_path: str
) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    for preset_key, df in results.items():
        preset = config["presets"][preset_key]
        base_filters = {
            k: v for k, v in preset["filters"].items() if k in config["filters"]
        }
        _write_sheet(wb, preset["name"], df, base_filters, config)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
