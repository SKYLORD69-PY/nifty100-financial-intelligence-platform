"""Radar chart generator — Sprint 3, Day 19.

8 axes, each winsorised to a comparable 0-100 scale against the FULL
91-company universe (not each peer group locally) — peer groups here
are only 3-7 members, too small for a statistically meaningful P10/P90
band on their own (scoring.MIN_COHORT_SIZE=5 would fail for most of
them). The company's own polygon uses its universe-normalised scores;
the dashed overlay is the simple average of those same universe-
normalised scores across its peer group (or across the full universe,
for the 36 companies with no peer group assigned).
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from analytics.edge_case_review import BS_SCALE_ANOMALY_IDS  # noqa: E402
from analytics.universe import build_universe  # noqa: E402

RADAR_AXES = [
    ("ROE", "return_on_equity_pct", True),
    ("ROCE", "return_on_capital_employed_pct", True),
    ("NPM", "net_profit_margin_pct", True),
    ("D/E", "debt_to_equity", False),
    ("FCF", "free_cash_flow_cr", True),
    ("PAT CAGR 5yr", "pat_cagr_5yr", True),
    ("Revenue CAGR 5yr", "revenue_cagr_5yr", True),
    ("Composite Score", "composite_score", True),
]


def build_radar_scores(scored_universe: pd.DataFrame) -> pd.DataFrame:
    """Adds one `_radarscore_<axis>` column per axis, winsorised 0-100
    against the full clean (non-BS-anomaly) universe."""
    df = scored_universe.copy()
    clean = df[~df["company_id"].isin(BS_SCALE_ANOMALY_IDS)]
    for label, col, higher_is_better in RADAR_AXES:
        if col == "composite_score":
            df[f"_radarscore_{label}"] = df[col]  # already 0-100, no re-scaling needed
            continue
        p10, p90 = clean[col].quantile(0.10), clean[col].quantile(0.90)
        if pd.isna(p10) or p90 == p10:
            df[f"_radarscore_{label}"] = np.nan
            continue
        clipped = df[col].clip(lower=p10, upper=p90)
        scaled = (clipped - p10) / (p90 - p10) * 100
        df[f"_radarscore_{label}"] = scaled if higher_is_better else (100 - scaled)
    return df


def _plot_radar(
    company_id: str,
    company_name: str,
    own_scores: list,
    ref_scores: list,
    ref_label: str,
    output_path: Path,
) -> None:
    labels = [a[0] for a in RADAR_AXES]
    n = len(labels)
    angles = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist()
    angles += angles[:1]

    own = [0 if pd.isna(v) else v for v in own_scores] + [
        0 if pd.isna(own_scores[0]) else own_scores[0]
    ]
    ref = [0 if pd.isna(v) else v for v in ref_scores] + [
        0 if pd.isna(ref_scores[0]) else ref_scores[0]
    ]

    fig, ax = plt.subplots(figsize=(6, 6), subplot_kw=dict(polar=True))
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_ylim(0, 100)
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(labels, fontsize=10)
    ax.set_yticks([25, 50, 75, 100])
    ax.set_yticklabels(["25", "50", "75", "100"], fontsize=8, color="gray")

    ax.plot(angles, own, color="#1F6FEB", linewidth=2, label=company_id)
    ax.fill(angles, own, color="#1F6FEB", alpha=0.25)
    ax.plot(
        angles, ref, color="#DA7B11", linewidth=1.5, linestyle="--", label=ref_label
    )

    ax.set_title(
        f"{company_id} — {company_name}\n(scores winsorised 0-100 vs Nifty 100 universe)",
        fontsize=11,
        pad=20,
    )
    ax.legend(loc="upper right", bbox_to_anchor=(1.3, 1.1), fontsize=9)
    plt.tight_layout()
    fig.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close(fig)


def generate_all_radar_charts(
    db_path: str = str(PROJECT_ROOT / "data" / "nifty100.db"),
    output_dir: str = str(PROJECT_ROOT / "reports" / "radar_charts"),
) -> int:
    import sqlite3

    from screener.engine import compute_composite_score, load_config

    universe = build_universe(db_path)
    config = load_config()
    scored = compute_composite_score(universe, config)
    radar_df = build_radar_scores(scored)

    conn = sqlite3.connect(db_path)
    peer_groups = pd.read_sql(
        "SELECT peer_group_name, company_id FROM peer_groups", conn
    )
    conn.close()

    score_cols = [f"_radarscore_{a[0]}" for a in RADAR_AXES]
    universe_avg = radar_df[score_cols].mean()

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    n_written = 0

    for _, row in radar_df.iterrows():
        cid = row["company_id"]
        own_scores = [row[c] for c in score_cols]
        if all(pd.isna(v) for v in own_scores):
            continue  # e.g. SBIN — no computable ratios at all, nothing to plot

        group_row = peer_groups[peer_groups["company_id"] == cid]
        if len(group_row):
            group_name = group_row.iloc[0]["peer_group_name"]
            peer_ids = set(
                peer_groups[peer_groups["peer_group_name"] == group_name]["company_id"]
            ) - {cid}
            peers = radar_df[radar_df["company_id"].isin(peer_ids)]
            if len(peers) > 0:
                ref_scores = [peers[c].mean() for c in score_cols]
                ref_label = f"{group_name} peer avg"
            else:
                ref_scores = list(universe_avg)
                ref_label = "Nifty 100 avg"
        else:
            ref_scores = list(universe_avg)
            ref_label = "Nifty 100 avg (no peer group assigned)"

        _plot_radar(
            cid,
            row["company_name"],
            own_scores,
            ref_scores,
            ref_label,
            output_dir / f"{cid}_radar.png",
        )
        n_written += 1

    return n_written


if __name__ == "__main__":
    n = generate_all_radar_charts()
    print(f"Generated {n} radar charts")
