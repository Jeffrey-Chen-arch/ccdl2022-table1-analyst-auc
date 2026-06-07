"""Stage 6B benchmark-mapping tests."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "outputs" / "tables" / "60B_auc_benchmark_mapping.csv"

pytestmark = pytest.mark.skipif(not MAP.exists(), reason="Stage 6B not run yet")


def _df():
    return pd.read_csv(MAP)


def test_main_spec_not_labelled_as_footnote_exact():
    row = _df()
    r = row[row["spec_id"] == "S01_raw_score_raw_label_main"].iloc[0]
    assert "reference only" in str(r["paper_anchor_label"]).lower()


def test_paper_footnote_like_spec_exists():
    assert "S01b_paper_footnote_like_raw_score_drift_label" in set(_df()["spec_id"])


def test_drift_and_consensus_drift_specs_exist():
    specs = set(_df()["spec_id"])
    assert "S02_paper_main_drift_score_drift_label" in specs
    assert "S04b_paper_consensus_like_median_score_drift_label" in specs
