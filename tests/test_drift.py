"""Unit tests for four-year drift."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccdl_auc import drift as dr  # noqa: E402


def test_drift_telescoping():
    # EPS: t-4..t = 1,2,3,4,5 -> changes all +1 -> drift = 1.0 = (5-1)/4
    out = dr.compute_four_year_drift(pd.Series([5.0]), pd.Series([4.0]), pd.Series([3.0]),
                                     pd.Series([2.0]), pd.Series([1.0]))
    assert float(out.iloc[0]) == 1.0


def test_drift_requires_full_four():
    out = dr.compute_four_year_drift(pd.Series([5.0]), pd.Series([4.0]), pd.Series([None]),
                                     pd.Series([2.0]), pd.Series([1.0]), require_full_four=True)
    assert pd.isna(out.iloc[0])


def test_drift_relaxed_skips_missing():
    out = dr.compute_four_year_drift(pd.Series([5.0]), pd.Series([4.0]), pd.Series([None]),
                                     pd.Series([2.0]), pd.Series([1.0]), require_full_four=False)
    assert pd.notna(out.iloc[0])


def test_actuals_period_sensitivity_has_both_column():
    import pandas as _pd
    p = Path(__file__).resolve().parents[1] / "outputs" / "tables" / "31_actuals_period_match_sensitivity.csv"
    if p.exists():
        assert "matched_both_nonmissing" in _pd.read_csv(p).columns
