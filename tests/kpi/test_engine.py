"""Integration tests for src/analytics/engine.py."""

import shutil
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from analytics.engine import run_ratio_engine  # noqa: E402


def test_run_ratio_engine_creates_table_and_outputs(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    source_db = repo_root / "data" / "nifty100.db"
    db_path = tmp_path / "nifty100.db"
    output_dir = tmp_path / "output"

    shutil.copy2(source_db, db_path)

    conn = sqlite3.connect(db_path)
    conn.execute("DROP TABLE IF EXISTS financial_ratios")
    conn.commit()
    conn.close()

    final = run_ratio_engine(db_path=str(db_path), output_dir=str(output_dir))

    conn = sqlite3.connect(db_path)
    row_count = conn.execute("SELECT COUNT(*) FROM financial_ratios").fetchone()[0]
    columns = [
        row[1] for row in conn.execute("PRAGMA table_info(financial_ratios)").fetchall()
    ]
    conn.close()

    assert len(final) == 1156
    assert row_count == len(final)
    assert "composite_quality_score" in columns
    assert "bs_scale_anomaly_flag" in columns
    assert (output_dir / "capital_allocation.csv").exists()
    assert (output_dir / "ratio_edge_cases.log").exists()
    assert "RATIO EDGE CASE LOG" in (output_dir / "ratio_edge_cases.log").read_text()
