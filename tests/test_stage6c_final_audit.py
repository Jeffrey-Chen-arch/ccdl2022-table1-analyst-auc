"""Stage 6C final-audit tests."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "outputs" / "tables"
MEMO = ROOT / "outputs" / "memo"

pytestmark = pytest.mark.skipif(not (TABLES / "61B_af_csv_implication_summary.csv").exists(),
                                reason="Stage 6C not run yet")


def test_af_csv_implication_summary_exists():
    df = pd.read_csv(TABLES / "61B_af_csv_implication_summary.csv")
    assert "public_code_reads_af_csv" in set(df["item"])
    assert "missing_detail_score_paper_test" in set(df["item"])


def test_drift_comparability_warning_exists():
    df = pd.read_csv(TABLES / "60C_drift_comparability_warning.csv")
    assert "S02_paper_main_drift_score_drift_label" in set(df["spec"])
    assert (df["recommended_interpretation"].str.contains("diagnostic", case=False)).any()


def test_summary_consensus_variants_exist():
    df = pd.read_csv(TABLES / "65_summary_consensus_variant_auc.csv")
    assert {"medest_latest_statpers", "meanest_latest_statpers"}.issubset(set(df["variant"]))
    assert "abs_gap_to_06362" in df.columns


def test_stage6c_draft_uses_unresolved_gap_language():
    txt = (MEMO / "66_stage6c_final_interpretation_draft.md").read_text(encoding="utf-8").lower()
    assert "unresolved analyst-score-construction" in txt
