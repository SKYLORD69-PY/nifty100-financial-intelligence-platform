"""Sprint 3 orchestration: screener + peer comparison, full pipeline.

Order matters: FCF CAGR must be persisted to financial_ratios before
composite scores are computed (composite score needs it), composite
scores must exist before presets run (presets sort by composite_score),
and the universe rebuild after persisting FCF CAGR picks up the new
column since build_universe() reads financial_ratios fresh each call.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from analytics import peer, peer_excel_export, radar_charts  # noqa: E402
from analytics.universe import build_universe  # noqa: E402
from screener import engine, excel_export  # noqa: E402

DB_PATH = str(PROJECT_ROOT / "data" / "nifty100.db")
OUTPUT_DIR = PROJECT_ROOT / "output"
REPORTS_DIR = PROJECT_ROOT / "reports" / "radar_charts"


def main():
    print("=" * 70)
    print("Sprint 3 — Screener + Peer Comparison Engine")
    print("=" * 70)

    print("\n[1/6] Computing + persisting FCF CAGR 5yr...")
    fcf_cagr = engine.compute_fcf_cagr_5yr(DB_PATH)
    engine.persist_fcf_cagr(DB_PATH, fcf_cagr)
    print(f"      {fcf_cagr['fcf_cagr_5yr'].notna().sum()} rows with a computed value")

    print("\n[2/6] Building universe + composite scores...")
    universe = build_universe(DB_PATH)
    config = engine.load_config()
    scored = engine.compute_composite_score(universe, config)
    print(
        f"      {len(scored)} companies, composite_score non-null: {scored['composite_score'].notna().sum()}"
    )

    print("\n[3/6] Running 6 preset screeners...")
    results = engine.run_all_presets(scored, config)
    for key, df in results.items():
        n = len(df)
        status = "OK" if 5 <= n <= 50 else "OUT OF RANGE (see SPRINT3_SUMMARY.md)"
        print(
            f"      {config['presets'][key]['name']:25s} {n:3d} companies  [{status}]"
        )
    excel_export.export_screener_output(
        results, config, str(OUTPUT_DIR / "screener_output.xlsx")
    )
    print(f"      Wrote {OUTPUT_DIR / 'screener_output.xlsx'}")

    print("\n[4/6] Computing peer percentiles (11 groups x 10 metrics)...")
    peer_pct = peer.compute_peer_percentiles(DB_PATH)
    peer.write_peer_percentiles_table(DB_PATH, peer_pct)
    unassigned = peer.unassigned_companies(DB_PATH)
    print(
        f"      {len(peer_pct)} rows, {peer_pct['peer_group_name'].nunique()} groups, "
        f"{len(unassigned)} companies with no peer group assigned"
    )

    print("\n[5/6] Exporting peer_comparison.xlsx...")
    peer_excel_export.export_peer_comparison(
        DB_PATH, str(OUTPUT_DIR / "peer_comparison.xlsx")
    )
    print(
        f"      Wrote {OUTPUT_DIR / 'peer_comparison.xlsx'} — the median row's =MEDIAN() formulas "
        f"calculate automatically when the file is opened in Excel/LibreOffice."
    )

    print("\n[6/6] Generating radar charts...")
    n_charts = radar_charts.generate_all_radar_charts(DB_PATH, str(REPORTS_DIR))
    print(f"      {n_charts} PNGs written to {REPORTS_DIR}")

    print("\nDone.")


if __name__ == "__main__":
    main()
